import AppKit
import AVFoundation
import Foundation
import MediaPlayer

// macOS 原生音频播放器：用 ffmpeg 把 B 站直播 FLV 解成 PCM，交给 AVAudioEngine
// 播放，并注册 MPNowPlayingInfoCenter / MPRemoteCommandCenter，让系统“正在播放”
// 控制器和媒体键可以暂停/继续。
//
// FLV 是连续流，拿到首个音频帧就能出声，比 HLS 分片起播快。暂停时直接结束
// ffmpeg 进程，立刻断开直播流；继续播放时再重新拉起。
// 参数：<url> <user_agent> <title> <artist> [ffmpeg]
// 第 5 个参数是 ffmpeg 可执行文件路径；省略时退回 PATH 查找，方便旧的调用方式。

let arguments = CommandLine.arguments
guard arguments.count >= 5, URL(string: arguments[1]) != nil else {
    fputs("usage: bili-audio-player <url> <user-agent> <title> <artist> [ffmpeg]\n", stderr)
    exit(2)
}
let streamURL = arguments[1]
let userAgent = arguments[2]
let title = arguments[3]
let artist = arguments[4]
let ffmpegPath = arguments.count >= 6 ? arguments[5] : ""

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)

let sampleRate: Double = 48_000
let channelCount = 2
/// 一次交给音频引擎的数据量：20ms，兼顾起播速度和调度开销。
let chunkFrames = 960
let bytesPerFrame = channelCount * MemoryLayout<Int16>.size
/// 起播前先攒这么多数据，避免首包抖动造成一开口就卡。
let prebufferBytes = bytesPerFrame * chunkFrames * 5
/// ffmpeg 中途退出后的重连间隔与上限；播满这么久视为稳定，清零计数。
let reconnectDelay: TimeInterval = 2
let maxReconnects = 3
let stableSeconds: TimeInterval = 60

final class LiveAudioPlayer {
    private let streamURL: String
    private let userAgent: String
    private let title: String
    private let artist: String

    private let engine = AVAudioEngine()
    private let player = AVAudioPlayerNode()
    private let format: AVAudioFormat
    private let nowPlaying = MPNowPlayingInfoCenter.default()
    private let remoteCommands = MPRemoteCommandCenter.shared()

    private var process: Process?
    private var stderrPipe: Pipe?
    private var readSource: DispatchSourceRead?
    private var stderrTask: Task<Void, Never>?
    private var pending = Data()
    private var scheduledFrames = 0
    private var renderedFrames = 0
    private var paused = false
    private var stopping = false
    private var connectedAt = Date()
    private var reconnects = 0
    private var lastError = ""

    private let ffmpegPath: String

    init(streamURL: String, userAgent: String, title: String, artist: String, ffmpegPath: String) {
        self.streamURL = streamURL
        self.userAgent = userAgent
        self.title = title
        self.artist = artist
        self.ffmpegPath = ffmpegPath
        guard let format = AVAudioFormat(
            commonFormat: .pcmFormatFloat32,
            sampleRate: sampleRate,
            channels: AVAudioChannelCount(channelCount),
            interleaved: false
        ) else {
            fputs("audio output format unsupported\n", stderr)
            exit(4)
        }
        self.format = format
        engine.attach(player)
        engine.connect(player, to: engine.mainMixerNode, format: format)

        remoteCommands.playCommand.addTarget { [weak self] _ in
            DispatchQueue.main.async { self?.resume() }
            return .success
        }
        remoteCommands.pauseCommand.addTarget { [weak self] _ in
            DispatchQueue.main.async { self?.pause() }
            return .success
        }
        remoteCommands.togglePlayPauseCommand.addTarget { [weak self] _ in
            DispatchQueue.main.async { self?.toggle() }
            return .success
        }
    }

    func start() {
        do {
            try engine.start()
        } catch {
            fputs("audio engine failed: \(error)\n", stderr)
            exit(4)
        }
        player.play()
        connect()
        publishState()
    }

    /// 拉起 ffmpeg：只取音频，低延迟参数，输出 48kHz 立体声 s16le 到 stdout。
    private func connect() {
        guard !paused, !stopping else { return }
        let ffmpeg = ffmpegPath.isEmpty ? Self.locateFFmpeg() : ffmpegPath
        guard !ffmpeg.isEmpty, FileManager.default.isExecutableFile(atPath: ffmpeg) else {
            fputs("audio stream failed: 未找到可用的 ffmpeg\n", stderr)
            exit(4)
        }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: ffmpeg)
        process.arguments = [
            "-hide_banner", "-loglevel", "error",
            "-user_agent", userAgent,
            "-headers", "Referer: https://live.bilibili.com/\r\n",
            "-fflags", "nobuffer",
            "-flags", "low_delay",
            "-probesize", "131072",
            "-analyzeduration", "500000",
            "-i", streamURL,
            "-vn",
            "-acodec", "pcm_s16le", "-ar", "48000", "-ac", "2",
            "-f", "s16le", "-",
        ]
        let output = Pipe()
        let errors = Pipe()
        process.standardOutput = output
        process.standardError = errors
        process.standardInput = FileHandle.nullDevice
        do {
            try process.run()
        } catch {
            fputs("audio stream failed: 启动 ffmpeg 失败：\(error)\n", stderr)
            exit(4)
        }
        self.process = process
        self.stderrPipe = errors
        connectedAt = Date()
        scheduledFrames = 0
        renderedFrames = 0
        pending.removeAll(keepingCapacity: true)

        let handle = output.fileHandleForReading
        let source = DispatchSource.makeReadSource(fileDescriptor: handle.fileDescriptor, queue: .main)
        source.setEventHandler { [weak self] in
            let available = Int(source.data)
            guard available > 0, let data = try? handle.read(upToCount: available), !data.isEmpty else {
                return
            }
            self?.ingest(data)
        }
        source.setCancelHandler { try? handle.close() }
        readSource = source
        source.resume()

        stderrTask = Task.detached { [weak self] in
            let text = String(data: errors.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
            let line = text.split(whereSeparator: \.isNewline).last.map(String.init) ?? ""
            await MainActor.run { self?.finish(process: process, errorLine: line) }
        }
    }

    private func ingest(_ data: Data) {
        guard !paused else { return }
        pending.append(data)
        let chunkBytes = chunkFrames * bytesPerFrame
        let ready = scheduledFrames - renderedFrames
        guard pending.count >= prebufferBytes || ready > 0 else { return }
        while pending.count >= chunkBytes {
            let slice = pending.prefix(chunkBytes)
            pending.removeFirst(chunkBytes)
            schedule(slice)
        }
    }

    private func schedule(_ slice: Data.SubSequence) {
        guard let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(chunkFrames)),
              let channels = buffer.floatChannelData else { return }
        buffer.frameLength = AVAudioFrameCount(chunkFrames)
        slice.withUnsafeBytes { raw in
            let samples = raw.bindMemory(to: Int16.self)
            for index in 0..<chunkFrames {
                channels[0][index] = Float(samples[index * 2]) / 32768.0
                channels[1][index] = Float(samples[index * 2 + 1]) / 32768.0
            }
        }
        scheduledFrames += chunkFrames
        player.scheduleBuffer(buffer) { [weak self] in
            DispatchQueue.main.async { self?.renderedFrames += chunkFrames }
        }
    }

    /// ffmpeg 退出：暂停导致的退出直接忽略；直播结束或读流失败则重连，多次失败后退出。
    private func finish(process: Process, errorLine: String) {
        guard self.process === process else { return }
        teardownConnection()
        if paused || stopping { return }
        if Date().timeIntervalSince(connectedAt) >= stableSeconds {
            reconnects = 0
        }
        reconnects += 1
        if !errorLine.isEmpty { lastError = errorLine }
        if reconnects > maxReconnects {
            fputs("audio stream failed: \(lastError)\n", stderr)
            exit(3)
        }
        fputs("audio reconnecting: \(lastError)\n", stderr)
        DispatchQueue.main.asyncAfter(deadline: .now() + reconnectDelay) { [weak self] in
            self?.connect()
        }
    }

    private func teardownConnection() {
        readSource?.cancel()
        readSource = nil
        process = nil
        stderrPipe = nil
        pending.removeAll(keepingCapacity: true)
    }

    /// 停掉 ffmpeg：先断开 stdout 读端让它收到 SIGPIPE，再终止进程。
    private func stopDecoder() {
        stderrPipe?.fileHandleForReading.readabilityHandler = nil
        if let process = process, process.isRunning {
            process.terminate()
        }
    }

    private func resume() {
        paused = false
        if process == nil { connect() }
        if !player.isPlaying { player.play() }
        publishState()
        fputs("remote: play\n", stderr)
    }

    private func pause() {
        paused = true
        player.pause()
        stopDecoder()
        publishState()
        fputs("remote: pause\n", stderr)
    }

    private func toggle() {
        if paused { resume() } else { pause() }
    }

    private func publishState() {
        nowPlaying.nowPlayingInfo = [
            MPMediaItemPropertyTitle: title,
            MPMediaItemPropertyArtist: artist,
            MPNowPlayingInfoPropertyIsLiveStream: true,
            MPNowPlayingInfoPropertyElapsedPlaybackTime: Double(renderedFrames) / sampleRate,
            MPNowPlayingInfoPropertyPlaybackRate: paused ? 0 : 1,
        ]
        nowPlaying.playbackState = paused ? .paused : .playing
    }

    func shutdown() {
        stopping = true
        stopDecoder()
        player.stop()
        engine.stop()
        exit(0)
    }

    /// 依次找 PATH、Homebrew 和 python.org/Xcode 默认搜索不到的常见位置。
    private static func locateFFmpeg() -> String {
        let environment = ProcessInfo.processInfo.environment["PATH"] ?? ""
        for directory in environment.split(separator: ":") {
            let candidate = "\(directory)/ffmpeg"
            if FileManager.default.isExecutableFile(atPath: candidate) {
                return candidate
            }
        }
        for candidate in ["/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"] {
            if FileManager.default.isExecutableFile(atPath: candidate) {
                return candidate
            }
        }
        return ""
    }
}

let player = LiveAudioPlayer(
    streamURL: streamURL, userAgent: userAgent, title: title, artist: artist,
    ffmpegPath: ffmpegPath
)

signal(SIGTERM) { _ in exit(0) }
signal(SIGINT) { _ in exit(0) }

player.start()
app.run()

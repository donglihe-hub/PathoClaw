package pathoclaw.qupath.bridge

import com.google.gson.Gson
import com.google.gson.GsonBuilder
import com.google.gson.reflect.TypeToken
import qupath.lib.gui.QuPathGUI

import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardOpenOption
import java.time.Instant
import java.util.UUID

class HandshakeWriter {
    static final String BRIDGE_VERSION = "0.1.0"
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create()

    final Path runtimeDir
    final Path sessionFile
    final Path configFile
    final String token

    HandshakeWriter(Path runtimeDir) {
        this.runtimeDir = runtimeDir
        Files.createDirectories(runtimeDir)
        this.sessionFile = runtimeDir.resolve("session.json")
        this.configFile = runtimeDir.resolve("config.json")
        this.token = loadOrCreateToken()
    }

    synchronized void writeSession(int port) {
        def payload = [
            pid           : ProcessHandle.current().pid(),
            port          : port,
            token         : token,
            qupath_version: QuPathGUI.getVersion().toString(),
            bridge_version: BRIDGE_VERSION,
            started_at    : Instant.now().toString(),
        ]
        writeJson(sessionFile, payload)
    }

    synchronized void deleteSession() {
        Files.deleteIfExists(sessionFile)
    }

    private String loadOrCreateToken() {
        if (Files.exists(configFile)) {
            def parsed = GSON.fromJson(Files.readString(configFile), new TypeToken<Map<String, Object>>() {}.getType())
            if (parsed instanceof Map && parsed.token instanceof String && !parsed.token.isBlank()) {
                return parsed.token
            }
        }

        def generated = UUID.randomUUID().toString()
        writeJson(configFile, [token: generated, created_at: Instant.now().toString()])
        return generated
    }

    private static void writeJson(Path path, Map payload) {
        Files.writeString(
                path,
                GSON.toJson(payload),
                StandardOpenOption.CREATE,
                StandardOpenOption.TRUNCATE_EXISTING,
                StandardOpenOption.WRITE
        )
    }
}

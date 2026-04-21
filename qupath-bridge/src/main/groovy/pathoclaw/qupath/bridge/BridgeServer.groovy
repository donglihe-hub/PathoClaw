package pathoclaw.qupath.bridge

import com.google.gson.Gson
import com.google.gson.GsonBuilder
import com.google.gson.reflect.TypeToken

import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.nio.charset.StandardCharsets
import java.util.Locale
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

class BridgeServer {

    private static final Gson GSON = new GsonBuilder().serializeNulls().create()

    private final BridgeContext context
    private final ActionDispatcher dispatcher
    private final ExecutorService requestExecutor = Executors.newCachedThreadPool()

    private ServerSocket serverSocket
    private Thread acceptThread

    BridgeServer(BridgeContext context) {
        this.context = context
        this.dispatcher = new ActionDispatcher(context)
    }

    synchronized void start() {
        if (serverSocket != null) {
            return
        }

        serverSocket = new ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
        acceptThread = new Thread(this.&acceptLoop, "PathClaw-Bridge-Acceptor")
        acceptThread.setDaemon(true)
        acceptThread.start()
        context.handshakeWriter.writeSession(serverSocket.getLocalPort())
    }

    synchronized void stop() {
        try {
            serverSocket?.close()
        } catch (IOException ignored) {
        } finally {
            serverSocket = null
            requestExecutor.shutdownNow()
            context.handshakeWriter.deleteSession()
        }
    }

    private void acceptLoop() {
        while (serverSocket != null && !serverSocket.isClosed()) {
            try {
                Socket socket = serverSocket.accept()
                requestExecutor.submit({ handleSocket(socket) } as Runnable)
            } catch (IOException ignored) {
                if (serverSocket == null || serverSocket.isClosed()) {
                    return
                }
            }
        }
    }

    private void handleSocket(Socket socket) {
        socket.withCloseable {
            try {
                def requestLine = readAsciiLine(socket)
                if (requestLine == null || requestLine.isBlank()) {
                    return
                }

                def requestParts = requestLine.split(" ", 3)
                def method = requestParts.length > 0 ? requestParts[0] : ""
                def path = requestParts.length > 1 ? requestParts[1] : ""
                def headers = readHeaders(socket)
                int contentLength = (headers["content-length"] ?: "0") as int
                String body = readBody(socket, contentLength)

                if (method != "POST") {
                    writeResponse(socket, 405, error("METHOD_NOT_ALLOWED", "Only POST requests are supported."))
                    return
                }

                if (!isAuthorized(headers)) {
                    writeResponse(socket, 401, error("UNAUTHORIZED", "Missing or invalid PathClaw token."))
                    return
                }

                def action = parseAction(path)
                def payload = parsePayload(body)
                def response = dispatcher.dispatch(action, payload)
                writeResponse(socket, 200, response)
            } catch (BridgeException exception) {
                writeResponse(socket, 400, error(exception.errorCode, exception.getMessage()))
            } catch (Throwable throwable) {
                writeResponse(socket, 500, error("INTERNAL_ERROR", throwable.getMessage() ?: throwable.getClass().getSimpleName()))
            }
        }
    }

    private static String parseAction(String rawPath) {
        def path = rawPath?.split("\\?", 2)[0] ?: ""
        def parts = path.tokenize("/")
        if (parts.size() != 4) {
            throw new BridgeException("INVALID_PATH", "Expected /api/v1/<namespace>/<action>.")
        }
        return "${parts[2]}.${parts[3]}"
    }

    private boolean isAuthorized(Map<String, String> headers) {
        def token = headers["x-pathclaw-token"]
        if (token == null && headers["authorization"]?.startsWith("Bearer ")) {
            token = headers["authorization"].substring("Bearer ".length())
        }
        return token == context.handshakeWriter.token
    }

    private static Map parsePayload(String body) {
        if (body == null || body.isBlank()) {
            return [:]
        }
        def parsed = GSON.fromJson(body, new TypeToken<Map<String, Object>>() {}.getType())
        if (!(parsed instanceof Map)) {
            throw new BridgeException("INVALID_REQUEST", "The request body must be a JSON object.")
        }
        return parsed as Map
    }

    private static Map<String, String> readHeaders(Socket socket) {
        Map<String, String> headers = [:]
        while (true) {
            def line = readAsciiLine(socket)
            if (line == null || line.isEmpty()) {
                return headers
            }
            int separator = line.indexOf(":")
            if (separator > 0) {
                headers[line.substring(0, separator).trim().toLowerCase(Locale.ROOT)] = line.substring(separator + 1).trim()
            }
        }
    }

    private static String readBody(Socket socket, int contentLength) {
        if (contentLength <= 0) {
            return ""
        }
        byte[] buffer = socket.getInputStream().readNBytes(contentLength)
        return new String(buffer, StandardCharsets.UTF_8)
    }

    private static String readAsciiLine(Socket socket) {
        ByteArrayOutputStream buffer = new ByteArrayOutputStream()
        int previous = -1
        while (true) {
            int current = socket.getInputStream().read()
            if (current == -1) {
                if (buffer.size() == 0) {
                    return null
                }
                break
            }
            if (previous == '\r' && current == '\n') {
                break
            }
            if (previous != -1) {
                buffer.write(previous)
            }
            previous = current
        }
        return buffer.toString(StandardCharsets.US_ASCII)
    }

    private static void writeResponse(Socket socket, int statusCode, Map payload) {
        byte[] body = GSON.toJson(payload).getBytes(StandardCharsets.UTF_8)
        StringBuilder header = new StringBuilder()
        header.append("HTTP/1.1 ").append(statusCode).append(" ").append(statusText(statusCode)).append("\r\n")
        header.append("Content-Type: application/json; charset=utf-8\r\n")
        header.append("Content-Length: ").append(body.length).append("\r\n")
        header.append("Connection: close\r\n")
        header.append("\r\n")

        socket.getOutputStream().write(header.toString().getBytes(StandardCharsets.US_ASCII))
        socket.getOutputStream().write(body)
        socket.getOutputStream().flush()
    }

    private static String statusText(int statusCode) {
        switch (statusCode) {
            case 200:
                return "OK"
            case 400:
                return "Bad Request"
            case 401:
                return "Unauthorized"
            case 405:
                return "Method Not Allowed"
            default:
                return "Internal Server Error"
        }
    }

    private static Map error(String code, String message) {
        return [
            ok        : false,
            error_code: code,
            message   : message,
            data      : [:],
        ]
    }
}

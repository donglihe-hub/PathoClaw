package pathoclaw.qupath.bridge

class BridgeException extends RuntimeException {
    final String errorCode

    BridgeException(String errorCode, String message) {
        super(message)
        this.errorCode = errorCode
    }

    BridgeException(String errorCode, String message, Throwable cause) {
        super(message, cause)
        this.errorCode = errorCode
    }
}

package pathoclaw.qupath.bridge

import javafx.application.Platform

import java.util.concurrent.Callable
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

class FxExecutor {

    static <T> T callAndWait(Callable<T> callable, long timeoutMillis = 30000L) {
        if (Platform.isFxApplicationThread()) {
            return callable.call()
        }

        def result = new AtomicReference<T>()
        def error = new AtomicReference<Throwable>()
        def latch = new CountDownLatch(1)

        Platform.runLater {
            try {
                result.set(callable.call())
            } catch (Throwable throwable) {
                error.set(throwable)
            } finally {
                latch.countDown()
            }
        }

        if (!latch.await(timeoutMillis, TimeUnit.MILLISECONDS)) {
            throw new BridgeException("FX_TIMEOUT", "Timed out while waiting for a JavaFX action to complete.")
        }

        if (error.get() != null) {
            if (error.get() instanceof RuntimeException) {
                throw (RuntimeException) error.get()
            }
            throw new RuntimeException(error.get())
        }

        return result.get()
    }

    static void runAndWait(Runnable runnable, long timeoutMillis = 30000L) {
        callAndWait({
            runnable.run()
            return null
        } as Callable<Object>, timeoutMillis)
    }
}

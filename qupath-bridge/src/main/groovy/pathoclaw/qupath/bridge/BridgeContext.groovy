package pathoclaw.qupath.bridge

import qupath.lib.gui.QuPathGUI
import qupath.lib.gui.viewer.QuPathViewer

class BridgeContext {
    final QuPathGUI qupath
    final HandshakeWriter handshakeWriter
    BridgeServer server

    BridgeContext(QuPathGUI qupath, HandshakeWriter handshakeWriter) {
        this.qupath = qupath
        this.handshakeWriter = handshakeWriter
    }

    QuPathViewer getActiveViewer() {
        def viewer = qupath.getViewerManager()?.getActiveViewer()
        if (viewer == null) {
            viewer = qupath.getViewer()
        }
        return viewer
    }

    QuPathViewer requireViewer() {
        def viewer = getActiveViewer()
        if (viewer == null) {
            throw new BridgeException("NO_ACTIVE_VIEWER", "No active QuPath viewer is available.")
        }
        return viewer
    }

    QuPathViewer requireOpenViewer() {
        def viewer = requireViewer()
        if (viewer.getImageData() == null || !viewer.hasServer()) {
            throw new BridgeException("NO_OPEN_IMAGE", "No image is open in the active QuPath viewer.")
        }
        return viewer
    }
}

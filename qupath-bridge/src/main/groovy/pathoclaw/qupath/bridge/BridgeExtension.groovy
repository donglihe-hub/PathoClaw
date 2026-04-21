package pathoclaw.qupath.bridge

import qupath.lib.common.Version
import qupath.lib.gui.QuPathGUI
import qupath.lib.gui.extensions.QuPathExtension

import java.nio.file.Paths

class BridgeExtension implements QuPathExtension {

    private BridgeServer server

    @Override
    void installExtension(QuPathGUI qupath) {
        if (server != null) {
            return
        }

        def runtimeDir = Paths.get(System.getProperty("user.home"), ".pathoclaw", "qupath")
        def handshakeWriter = new HandshakeWriter(runtimeDir)
        def context = new BridgeContext(qupath, handshakeWriter)
        def bridgeServer = new BridgeServer(context)
        context.server = bridgeServer
        bridgeServer.start()
        server = bridgeServer
    }

    @Override
    String getName() {
        return "PathClaw QuPath Bridge"
    }

    @Override
    String getDescription() {
        return "Bounded localhost control bridge for QuPath viewer navigation and annotations."
    }

    @Override
    Version getQuPathVersion() {
        return QuPathGUI.getVersion()
    }

    @Override
    Version getVersion() {
        return Version.parse(HandshakeWriter.BRIDGE_VERSION)
    }
}

package pathoclaw.qupath.bridge

import qupath.lib.gui.QuPathGUI
import qupath.lib.projects.Project
import qupath.lib.projects.ProjectIO
import qupath.lib.projects.ProjectImageEntry
import qupath.lib.projects.Projects

import java.awt.image.BufferedImage
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.Paths
import java.net.URI

class ImageController {

    private final BridgeContext context

    ImageController(BridgeContext context) {
        this.context = context
    }

    Map ping(Map payload = [:]) {
        def viewer = context.getActiveViewer()
        boolean imageOpen = viewer != null && viewer.getImageData() != null && viewer.hasServer()
        return [
            bridge_version: HandshakeWriter.BRIDGE_VERSION,
            qupath_version: QuPathGUI.getVersion().toString(),
            image_open    : imageOpen,
            image_name    : imageOpen ? viewer.getServer().getMetadata().getName() : null,
        ]
    }

    Map openImage(Map payload) {
        def rawPath = payload.path
        if (!(rawPath instanceof String) || rawPath.isBlank()) {
            throw new BridgeException("INVALID_REQUEST", "app.open_image requires a non-empty path string.")
        }

        Path slidePath = Paths.get(rawPath).toAbsolutePath().normalize()
        if (!Files.exists(slidePath)) {
            throw new BridgeException("IMAGE_NOT_FOUND", "Slide does not exist: ${slidePath}")
        }

        return FxExecutor.callAndWait({
            def project = ensureRuntimeProject()
            context.qupath.setProject(project)
            context.qupath.refreshProject()

            def viewer = context.requireViewer()
            if (sameImageOpen(viewer, slidePath)) {
                attachViewerImageToProject(project, viewer, slidePath)
                return metadataForViewer(context.requireOpenViewer(), project)
            }

            def entry = findProjectEntry(project, slidePath)

            boolean opened = false
            if (entry != null) {
                persistViewerImage(project, viewer)
                if (viewer.getImageData() != null) {
                    viewer.setImageData(null)
                }
                opened = context.qupath.openImageEntry(entry)
            }

            if (!opened) {
                try {
                    opened = context.qupath.openImage(viewer, slidePath.toString(), false, false)
                } catch (Exception exc) {
                    throw new BridgeException("IMAGE_OPEN_FAILED", "QuPath failed to open ${slidePath}.", exc)
                }
            }

            def openViewer = context.requireOpenViewer()
            if (!opened && !sameImageOpen(openViewer, slidePath)) {
                throw new BridgeException("IMAGE_OPEN_FAILED", "QuPath failed to open ${slidePath}.")
            }

            attachViewerImageToProject(project, openViewer, slidePath)
            context.qupath.refreshProject()
            return metadataForViewer(openViewer, project)
        } as java.util.concurrent.Callable<Map>)
    }

    Map closeImage(Map payload = [:]) {
        return FxExecutor.callAndWait({
            def viewer = context.requireViewer()
            if (viewer.getImageData() == null) {
                return [closed: false, image_name: null]
            }
            def imageName = viewer.getServer().getMetadata().getName()
            viewer.setImageData(null)
            return [closed: true, image_name: imageName]
        } as java.util.concurrent.Callable<Map>)
    }

    Map saveProject(Map payload = [:]) {
        return FxExecutor.callAndWait({
            Project<BufferedImage> project = context.qupath.getProject()
            if (project == null) {
                throw new BridgeException("PROJECT_NOT_OPEN", "No QuPath project is currently attached to the viewer.")
            }

            def viewer = context.getActiveViewer()
            if (viewer != null && viewer.getImageData() != null) {
                ProjectImageEntry<BufferedImage> entry = project.getEntry(viewer.getImageData())
                if (entry != null) {
                    entry.saveImageData(viewer.getImageData())
                }
            }
            project.syncChanges()
            return [project_path: project.getPath().toString()]
        } as java.util.concurrent.Callable<Map>)
    }

    Map shutdown(Map payload = [:]) {
        new Thread({
            try {
                Thread.sleep(250L)
                context.server?.stop()
            } finally {
                javafx.application.Platform.exit()
            }
        }, "PathClaw-QuPath-Shutdown").start()
        return [scheduled: true]
    }

    private Project<BufferedImage> ensureRuntimeProject() {
        Path projectPath = context.handshakeWriter.runtimeDir.resolve("pathclaw-runtime" + ProjectIO.getProjectExtension())
        Project<BufferedImage> project = context.qupath.getProject()
        if (project != null && project.getPath().toString() == projectPath.toString()) {
            return project
        }

        if (Files.exists(projectPath)) {
            project = ProjectIO.loadProject(projectPath.toFile(), BufferedImage.class)
        } else {
            project = Projects.createProject(projectPath.toFile(), BufferedImage.class)
        }

        context.qupath.setProject(project)
        context.qupath.refreshProject()
        return project
    }

    private static ProjectImageEntry<BufferedImage> attachViewerImageToProject(
            Project<BufferedImage> project,
            def viewer,
            Path slidePath
    ) {
        def imageData = viewer.getImageData()
        if (imageData == null || !viewer.hasServer()) {
            throw new BridgeException("NO_OPEN_IMAGE", "No image is open in the active QuPath viewer.")
        }

        ProjectImageEntry<BufferedImage> entry = project.getEntry(imageData)
        if (entry != null) {
            entry.saveImageData(imageData)
            project.syncChanges()
            return entry
        }

        entry = findProjectEntry(project, slidePath)
        if (entry != null) {
            entry.saveImageData(imageData)
            project.syncChanges()
            return entry
        }

        def builder = imageData.getServerBuilder()
        if (builder == null && viewer.hasServer()) {
            builder = viewer.getServer().getBuilder()
        }
        if (builder == null) {
            throw new BridgeException("IMAGE_OPEN_FAILED", "QuPath did not expose a reusable server builder for ${slidePath}.")
        }

        entry = project.addImage(builder)
        entry.saveImageData(imageData)
        project.syncChanges()
        return entry
    }

    private static void persistViewerImage(Project<BufferedImage> project, def viewer) {
        if (viewer == null || viewer.getImageData() == null) {
            return
        }
        ProjectImageEntry<BufferedImage> entry = project.getEntry(viewer.getImageData())
        if (entry != null) {
            entry.saveImageData(viewer.getImageData())
            project.syncChanges()
        }
    }

    private static ProjectImageEntry<BufferedImage> findProjectEntry(Project<BufferedImage> project, Path slidePath) {
        def slideName = slidePath.getFileName().toString()
        URI targetUri = slidePath.toUri().normalize()
        for (ProjectImageEntry<BufferedImage> entry : project.getImageList()) {
            if (matchesSlide(entry, slidePath, targetUri, slideName)) {
                return entry
            }
        }
        return null
    }

    private static boolean matchesSlide(
            ProjectImageEntry<BufferedImage> entry,
            Path slidePath,
            URI targetUri,
            String slideName
    ) {
        try {
            for (URI uri : entry.getURIs()) {
                if (uri == null) {
                    continue
                }
                if (uri.normalize() == targetUri) {
                    return true
                }
                if (uri.getScheme() == null || uri.getScheme() == "file") {
                    try {
                        if (Paths.get(uri).toAbsolutePath().normalize() == slidePath) {
                            return true
                        }
                    } catch (Exception ignored) {
                    }
                }
            }
        } catch (Exception ignored) {
        }
        return entry.getOriginalImageName() == slideName || entry.getImageName() == slideName
    }

    private static boolean sameImageOpen(def viewer, Path slidePath) {
        if (viewer == null || viewer.getImageData() == null || !viewer.hasServer()) {
            return false
        }

        try {
            def serverPath = viewer.getImageData().getServerPath()
            if (serverPath instanceof String && !serverPath.isBlank()) {
                def normalized = normalizePathString(serverPath)
                if (normalized != null && normalized == slidePath) {
                    return true
                }
            }
        } catch (Exception ignored) {
        }

        try {
            for (URI uri : viewer.getServer().getURIs()) {
                if (uri == null) {
                    continue
                }
                if (uri.normalize() == slidePath.toUri().normalize()) {
                    return true
                }
                if (uri.getScheme() == null || uri.getScheme() == "file") {
                    try {
                        if (Paths.get(uri).toAbsolutePath().normalize() == slidePath) {
                            return true
                        }
                    } catch (Exception ignored) {
                    }
                }
            }
        } catch (Exception ignored) {
        }

        return false
    }

    private static Path normalizePathString(String value) {
        try {
            if (value.contains("://")) {
                URI uri = URI.create(value)
                if (uri.getScheme() == "file") {
                    return Paths.get(uri).toAbsolutePath().normalize()
                }
                return null
            }
            return Paths.get(value).toAbsolutePath().normalize()
        } catch (Exception ignored) {
            return null
        }
    }

    private static Map metadataForViewer(def viewer, Project<BufferedImage> project) {
        def server = viewer.getServer()
        def metadata = server.getMetadata()
        def pixelWidth = metadata.getPixelWidthMicrons()
        def pixelHeight = metadata.getPixelHeightMicrons()
        return [
            image_name       : metadata.getName(),
            width            : server.getWidth(),
            height           : server.getHeight(),
            pixel_size_um    : (Double.isNaN(pixelWidth) || Double.isNaN(pixelHeight)) ? null : [x: pixelWidth, y: pixelHeight],
            magnification    : metadata.getMagnification(),
            preferred_levels : metadata.getPreferredDownsamplesArray() as List,
            project_path     : project.getPath().toString(),
        ]
    }
}

package pathoclaw.qupath.bridge

import javafx.embed.swing.SwingFXUtils
import javafx.scene.SnapshotParameters
import javafx.scene.image.WritableImage
import javafx.scene.layout.Pane
import javafx.scene.transform.Transform
import qupath.lib.regions.RegionRequest

import javax.imageio.ImageIO
import java.awt.Graphics2D
import java.awt.RenderingHints
import java.awt.geom.Rectangle2D
import java.awt.image.BufferedImage
import java.nio.file.Path
import java.nio.file.Paths
import java.util.Locale

class ViewerController {

    private final BridgeContext context

    ViewerController(BridgeContext context) {
        this.context = context
    }

    Map getState(Map payload = [:]) {
        def viewer = context.requireOpenViewer()
        return serializeViewerState(viewer)
    }

    Map navigate(Map payload) {
        double centerX = requireDouble(payload, "center_x")
        double centerY = requireDouble(payload, "center_y")
        double downsample = requireDouble(payload, "downsample")
        if (downsample <= 0) {
            throw new BridgeException("INVALID_DOWNSAMPLE", "Viewer downsample must be positive.")
        }

        def viewer = context.requireOpenViewer()
        validatePoint(viewer, centerX, centerY)
        FxExecutor.runAndWait({
            viewer.setDownsampleFactor(downsample)
            viewer.setCenterPixelLocation(centerX, centerY)
            viewer.repaint()
        })
        return serializeViewerState(viewer)
    }

    Map snapshot(Map payload) {
        int width = requirePositiveInt(payload, "width")
        int height = requirePositiveInt(payload, "height")
        boolean includeOverlays = payload.include_overlays == null ? true : Boolean.parseBoolean(payload.include_overlays.toString())
        Path outputPath = requireOutputPath(payload, "path")

        def viewer = context.requireOpenViewer()
        BufferedImage image = includeOverlays ? snapshotWithOverlays(viewer, width, height) : snapshotWithoutOverlays(viewer, width, height)
        writeImage(outputPath, image)

        return [
            path : outputPath.toString(),
            width: image.getWidth(),
            height: image.getHeight(),
            state: serializeViewerState(viewer),
        ]
    }

    Map getThumbnail(Map payload) {
        int maxSize = requirePositiveInt(payload, "max_size")
        Path outputPath = requireOutputPath(payload, "path")
        def viewer = context.requireOpenViewer()
        BufferedImage thumbnail = viewer.getRGBThumbnail()
        if (thumbnail == null) {
            throw new BridgeException("THUMBNAIL_FAILED", "QuPath did not return a thumbnail for the current viewer.")
        }
        BufferedImage scaled = scaleWithin(thumbnail, maxSize)
        writeImage(outputPath, scaled)
        return [
            path : outputPath.toString(),
            width: scaled.getWidth(),
            height: scaled.getHeight(),
        ]
    }

    private static BufferedImage snapshotWithOverlays(def viewer, int width, int height) {
        return FxExecutor.callAndWait({
            Pane pane = viewer.getView()
            if (pane.getWidth() <= 0 || pane.getHeight() <= 0) {
                throw new BridgeException("SNAPSHOT_FAILED", "The QuPath viewer pane is not ready for a snapshot yet.")
            }

            def params = new SnapshotParameters()
            params.setTransform(Transform.scale(width / pane.getWidth(), height / pane.getHeight()))
            WritableImage writableImage = new WritableImage(width, height)
            def snapshot = pane.snapshot(params, writableImage)
            return ensureRgbImage(SwingFXUtils.fromFXImage(snapshot, null))
        } as java.util.concurrent.Callable<BufferedImage>)
    }

    private static BufferedImage snapshotWithoutOverlays(def viewer, int width, int height) {
        Rectangle2D bounds = viewer.getDisplayedRegionShape().getBounds2D()
        def request = RegionRequest.createInstance(
                viewer.getServer().getPath(),
                viewer.getDownsampleFactor(),
                (int) Math.floor(bounds.getX()),
                (int) Math.floor(bounds.getY()),
                (int) Math.ceil(bounds.getWidth()),
                (int) Math.ceil(bounds.getHeight()),
                viewer.getZPosition(),
                viewer.getTPosition()
        )
        BufferedImage region = viewer.getServer().readRegion(request)
        if (region == null) {
            throw new BridgeException("SNAPSHOT_FAILED", "QuPath could not render the visible region.")
        }
        return scaleTo(region, width, height)
    }

    private static BufferedImage scaleWithin(BufferedImage image, int maxSize) {
        double scale = Math.min(1.0d, Math.min(maxSize / (double) image.getWidth(), maxSize / (double) image.getHeight()))
        int width = Math.max(1, (int) Math.round(image.getWidth() * scale))
        int height = Math.max(1, (int) Math.round(image.getHeight() * scale))
        return scaleTo(image, width, height)
    }

    private static BufferedImage scaleTo(BufferedImage image, int width, int height) {
        BufferedImage scaled = new BufferedImage(width, height, BufferedImage.TYPE_INT_RGB)
        Graphics2D graphics = scaled.createGraphics()
        graphics.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BICUBIC)
        graphics.setRenderingHint(RenderingHints.KEY_RENDERING, RenderingHints.VALUE_RENDER_QUALITY)
        graphics.drawImage(ensureRgbImage(image), 0, 0, width, height, null)
        graphics.dispose()
        return scaled
    }

    private static BufferedImage ensureRgbImage(BufferedImage image) {
        if (image.getType() == BufferedImage.TYPE_INT_RGB) {
            return image
        }
        BufferedImage converted = new BufferedImage(image.getWidth(), image.getHeight(), BufferedImage.TYPE_INT_RGB)
        Graphics2D graphics = converted.createGraphics()
        graphics.drawImage(image, 0, 0, null)
        graphics.dispose()
        return converted
    }

    private static void writeImage(Path outputPath, BufferedImage image) {
        String format = imageFormat(outputPath)
        ImageIO.write(image, format, outputPath.toFile())
    }

    private static String imageFormat(Path path) {
        def name = path.getFileName().toString().toLowerCase(Locale.ROOT)
        if (name.endsWith(".jpg") || name.endsWith(".jpeg")) {
            return "jpg"
        }
        return "png"
    }

    private static Path requireOutputPath(Map payload, String key) {
        def raw = payload[key]
        if (!(raw instanceof String) || raw.isBlank()) {
            throw new BridgeException("INVALID_REQUEST", "Missing output path field '${key}'.")
        }
        def path = Paths.get(raw).toAbsolutePath().normalize()
        if (path.getParent() != null) {
            path.getParent().toFile().mkdirs()
        }
        return path
    }

    private static int requirePositiveInt(Map payload, String key) {
        if (!(payload[key] instanceof Number) || ((Number) payload[key]).intValue() <= 0) {
            throw new BridgeException("INVALID_REQUEST", "Field '${key}' must be a positive integer.")
        }
        return ((Number) payload[key]).intValue()
    }

    private static double requireDouble(Map payload, String key) {
        if (!(payload[key] instanceof Number)) {
            throw new BridgeException("INVALID_REQUEST", "Field '${key}' must be numeric.")
        }
        return ((Number) payload[key]).doubleValue()
    }

    private static void validatePoint(def viewer, double x, double y) {
        if (x < 0 || y < 0 || x > viewer.getServerWidth() || y > viewer.getServerHeight()) {
            throw new BridgeException("OUT_OF_BOUNDS", "The requested viewer center lies outside the current image.")
        }
    }

    private static Map serializeViewerState(def viewer) {
        return [
            image_name   : viewer.getServer().getMetadata().getName(),
            server_width : viewer.getServerWidth(),
            server_height: viewer.getServerHeight(),
            center_x     : viewer.getCenterPixelX(),
            center_y     : viewer.getCenterPixelY(),
            downsample   : viewer.getDownsampleFactor(),
            rotation     : viewer.getRotation(),
            z            : viewer.getZPosition(),
            t            : viewer.getTPosition(),
        ]
    }
}

package pathoclaw.qupath.bridge

import qupath.lib.geom.Point2
import qupath.lib.io.PathIO
import qupath.lib.objects.PathObject
import qupath.lib.objects.PathObjects
import qupath.lib.objects.classes.PathClass
import qupath.lib.regions.ImagePlane
import qupath.lib.roi.ROIs
import qupath.lib.roi.interfaces.ROI

import java.nio.file.Path
import java.nio.file.Paths

class AnnotationController {

    private final BridgeContext context

    AnnotationController(BridgeContext context) {
        this.context = context
    }

    Map list(Map payload = [:]) {
        def viewer = context.requireOpenViewer()
        def annotations = new ArrayList<>(viewer.getImageData().getHierarchy().getAnnotationObjects())
        return [
            count      : annotations.size(),
            annotations: annotations.collect { serialize(it) },
        ]
    }

    Map createPoint(Map payload) {
        double x = requireDouble(payload, "x")
        double y = requireDouble(payload, "y")
        def viewer = context.requireOpenViewer()
        validatePoint(viewer, x, y)

        def plane = ImagePlane.getPlane(viewer.getZPosition(), viewer.getTPosition())
        ROI roi = ROIs.createPointsROI(x, y, plane)
        def object = createAnnotationObject(roi, payload)
        return [annotation: serialize(object)]
    }

    Map createRectangle(Map payload) {
        double x = requireDouble(payload, "x")
        double y = requireDouble(payload, "y")
        double width = requireDouble(payload, "width")
        double height = requireDouble(payload, "height")
        if (width <= 0 || height <= 0) {
            throw new BridgeException("INVALID_RECTANGLE", "Rectangle width and height must be positive.")
        }

        def viewer = context.requireOpenViewer()
        validateRectangle(viewer, x, y, width, height)

        def plane = ImagePlane.getPlane(viewer.getZPosition(), viewer.getTPosition())
        ROI roi = ROIs.createRectangleROI(x, y, width, height, plane)
        def object = createAnnotationObject(roi, payload)
        return [annotation: serialize(object)]
    }

    Map createPolygon(Map payload) {
        def points = payload.points
        if (!(points instanceof Collection) || points.size() < 3) {
            throw new BridgeException("INVALID_POLYGON", "Polygon annotations require at least three points.")
        }

        def viewer = context.requireOpenViewer()
        double[] xs = new double[points.size()]
        double[] ys = new double[points.size()]
        int index = 0
        for (Object point : points) {
            if (!(point instanceof Map)) {
                throw new BridgeException("INVALID_POLYGON", "Polygon points must be JSON objects with x and y fields.")
            }
            double x = requireDouble(point as Map, "x")
            double y = requireDouble(point as Map, "y")
            validatePoint(viewer, x, y)
            xs[index] = x
            ys[index] = y
            index++
        }

        def plane = ImagePlane.getPlane(viewer.getZPosition(), viewer.getTPosition())
        ROI roi = ROIs.createPolygonROI(xs, ys, plane)
        def object = createAnnotationObject(roi, payload)
        return [annotation: serialize(object)]
    }

    Map select(Map payload) {
        def viewer = context.requireOpenViewer()
        def object = findAnnotation(viewer, requireString(payload, "id"))
        FxExecutor.runAndWait({
            viewer.setSelectedObject(object)
            viewer.repaint()
        })
        return [annotation: serialize(object)]
    }

    Map delete(Map payload) {
        def viewer = context.requireOpenViewer()
        def hierarchy = viewer.getImageData().getHierarchy()
        def object = findAnnotation(viewer, requireString(payload, "id"))
        boolean removed = FxExecutor.callAndWait({
            hierarchy.removeObject(object, true)
        } as java.util.concurrent.Callable<Boolean>)
        return [deleted: removed, id: object.getID().toString()]
    }

    Map clear(Map payload = [:]) {
        def viewer = context.requireOpenViewer()
        def hierarchy = viewer.getImageData().getHierarchy()
        def annotations = new ArrayList<>(hierarchy.getAnnotationObjects())
        FxExecutor.runAndWait({
            hierarchy.removeObjects(annotations, true)
            viewer.setSelectedObject(null)
            viewer.repaint()
        })
        return [count: annotations.size()]
    }

    Map exportGeoJson(Map payload) {
        def viewer = context.requireOpenViewer()
        def outputPath = requireOutputPath(payload, "path")
        def annotations = new ArrayList<>(viewer.getImageData().getHierarchy().getAnnotationObjects())
        PathIO.exportObjectsAsGeoJSON(
                outputPath,
                annotations,
                PathIO.GeoJsonExportOptions.FEATURE_COLLECTION,
                PathIO.GeoJsonExportOptions.PRETTY_JSON,
                PathIO.GeoJsonExportOptions.EXCLUDE_MEASUREMENTS
        )
        return [path: outputPath.toString(), count: annotations.size()]
    }

    private PathObject createAnnotationObject(ROI roi, Map payload) {
        def viewer = context.requireOpenViewer()
        def hierarchy = viewer.getImageData().getHierarchy()
        def object = PathObjects.createAnnotationObject(roi)
        if (payload.classification instanceof String && !payload.classification.isBlank()) {
            object.setPathClass(PathClass.fromString(payload.classification as String))
        }
        if (payload.name instanceof String && !payload.name.isBlank()) {
            object.setName(payload.name as String)
        }

        FxExecutor.runAndWait({
            hierarchy.addObject(object)
            viewer.setSelectedObject(object)
            viewer.repaint()
        })

        return object
    }

    private PathObject findAnnotation(def viewer, String id) {
        def annotations = viewer.getImageData().getHierarchy().getAnnotationObjects()
        for (PathObject object : annotations) {
            if (object.getID().toString() == id) {
                return object
            }
        }
        throw new BridgeException("ANNOTATION_NOT_FOUND", "Annotation ${id} was not found.")
    }

    private static double requireDouble(Map payload, String key) {
        if (!payload.containsKey(key)) {
            throw new BridgeException("INVALID_REQUEST", "Missing numeric field '${key}'.")
        }
        return ((Number) payload[key]).doubleValue()
    }

    private static String requireString(Map payload, String key) {
        def value = payload[key]
        if (!(value instanceof String) || value.isBlank()) {
            throw new BridgeException("INVALID_REQUEST", "Missing string field '${key}'.")
        }
        return value
    }

    private static Path requireOutputPath(Map payload, String key) {
        def raw = requireString(payload, key)
        def path = Paths.get(raw).toAbsolutePath().normalize()
        if (path.getParent() != null) {
            path.getParent().toFile().mkdirs()
        }
        return path
    }

    private static void validatePoint(def viewer, double x, double y) {
        if (x < 0 || y < 0 || x > viewer.getServerWidth() || y > viewer.getServerHeight()) {
            throw new BridgeException("OUT_OF_BOUNDS", "The requested point lies outside the current image bounds.")
        }
    }

    private static void validateRectangle(def viewer, double x, double y, double width, double height) {
        validatePoint(viewer, x, y)
        validatePoint(viewer, x + width, y + height)
    }

    private static Map serialize(PathObject object) {
        ROI roi = object.getROI()
        return [
            id            : object.getID().toString(),
            type          : roi == null ? null : roi.getClass().getSimpleName(),
            classification: object.getPathClass() == null ? null : object.getPathClass().toString(),
            name          : object.getName(),
            bounds        : roi == null ? null : [
                x     : roi.getBoundsX(),
                y     : roi.getBoundsY(),
                width : roi.getBoundsWidth(),
                height: roi.getBoundsHeight(),
            ],
            points        : roi == null ? [] : roi.getAllPoints().collect { Point2 point ->
                [x: point.getX(), y: point.getY()]
            },
        ]
    }
}

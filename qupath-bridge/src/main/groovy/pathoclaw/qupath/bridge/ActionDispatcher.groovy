package pathoclaw.qupath.bridge

class ActionDispatcher {

    private final ImageController imageController
    private final ViewerController viewerController
    private final AnnotationController annotationController

    ActionDispatcher(BridgeContext context) {
        this.imageController = new ImageController(context)
        this.viewerController = new ViewerController(context)
        this.annotationController = new AnnotationController(context)
    }

    Map dispatch(String action, Map payload) {
        switch (action) {
            case "app.ping":
                return ok("Bridge is reachable.", imageController.ping(payload))
            case "app.open_image":
                return ok("Image opened.", imageController.openImage(payload))
            case "app.close_image":
                return ok("Image closed.", imageController.closeImage(payload))
            case "app.shutdown":
                return ok("Shutdown requested.", imageController.shutdown(payload))
            case "viewer.get_state":
                return ok("Viewer state retrieved.", viewerController.getState(payload))
            case "viewer.navigate":
                return ok("Viewer navigated.", viewerController.navigate(payload))
            case "viewer.snapshot":
                return ok("Viewer snapshot exported.", viewerController.snapshot(payload))
            case "viewer.get_thumbnail":
                return ok("Viewer thumbnail exported.", viewerController.getThumbnail(payload))
            case "annotations.list":
                return ok("Annotations listed.", annotationController.list(payload))
            case "annotations.create_point":
                return ok("Point annotation created.", annotationController.createPoint(payload))
            case "annotations.create_rectangle":
                return ok("Rectangle annotation created.", annotationController.createRectangle(payload))
            case "annotations.create_polygon":
                return ok("Polygon annotation created.", annotationController.createPolygon(payload))
            case "annotations.select":
                return ok("Annotation selected.", annotationController.select(payload))
            case "annotations.delete":
                return ok("Annotation deleted.", annotationController.delete(payload))
            case "annotations.clear":
                return ok("Annotations cleared.", annotationController.clear(payload))
            case "annotations.export_geojson":
                return ok("Annotations exported.", annotationController.exportGeoJson(payload))
            case "project.save":
                return ok("Project saved.", imageController.saveProject(payload))
            default:
                throw new BridgeException("UNKNOWN_ACTION", "Unsupported bridge action: ${action}")
        }
    }

    private static Map ok(String message, Map data) {
        return [
            ok        : true,
            error_code: null,
            message   : message,
            data      : data ?: [:],
        ]
    }
}

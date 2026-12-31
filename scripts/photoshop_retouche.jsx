// AquarelleAuto — retouche Photoshop (ExtendScript), généré par steps/photoshop.py
// à partir de la configuration. Les jetons __...__ sont remplacés avant exécution.
//
// Principes (voir le skill « photoshop-scripting ») :
// - DialogModes.NO pendant le traitement (sinon les dialogues de sauvegarde
//   bloquent l'AppleEvent appelant), restauré en fin de script ;
// - redimensionnement proportionnel (resizeImage prend deux dimensions) ;
// - Niveaux via l'API DOM documentée ArtLayer.adjustLevels, valeurs bornées
//   à la plage documentée 0..253 ;
// - la classe d'options saveAs décide du format réel, pas l'extension du nom.

#target photoshop

(function () {
    var TARGET_WIDTH = __TARGET_WIDTH__;
    var TARGET_HEIGHT = __TARGET_HEIGHT__;
    var BORDER_CROP = __BORDER_CROP__;
    var IN_BLACK = __LEVELS_IN_BLACK__;
    var IN_WHITE = __LEVELS_IN_WHITE__;
    var OUT_BLACK = __LEVELS_OUT_BLACK__;
    var OUT_WHITE = __LEVELS_OUT_WHITE__;
    var pairs = "__FILES_JSON__".split("|||");

    function clamp253(v) {
        return Math.max(0, Math.min(253, Math.round(v)));
    }

    function applyLevels(doc) {
        if (IN_BLACK === 0 && IN_WHITE === 255 && OUT_BLACK === 0 && OUT_WHITE === 255) {
            return; // niveau neutre par défaut : rien à faire
        }
        doc.activeLayer.adjustLevels(
            clamp253(IN_BLACK), clamp253(IN_WHITE), 1.0,
            clamp253(OUT_BLACK), clamp253(OUT_WHITE)
        );
    }

    function saveOptionsFor(dst) {
        // File n'a pas de getExtension() en ExtendScript : parser le nom.
        var ext = dst.name.substring(dst.name.lastIndexOf(".") + 1).toLowerCase();
        var opts;
        if (ext === "png") {
            opts = new PNGSaveOptions();
            opts.compression = 6;
            opts.interlaced = false;
        } else if (ext === "jpg" || ext === "jpeg") {
            opts = new JPEGSaveOptions();
            opts.quality = 10; // échelle 0..12
            opts.embedColorProfile = true;
            opts.formatOptions = FormatOptions.STANDARDBASELINE;
            opts.matte = MatteType.NONE;
        } else if (ext === "tif" || ext === "tiff") {
            opts = new TiffSaveOptions();
            opts.embedColorProfile = true;
            opts.imageCompression = TIFFEncoding.NONE;
        } else {
            opts = new PhotoshopSaveOptions(); // PSD par défaut
            opts.embedColorProfile = true;
        }
        return opts;
    }

    var savedDialogs = app.displayDialogs;
    app.displayDialogs = DialogModes.NO;
    try {
        for (var i = 0; i < pairs.length; i += 2) {
            var doc = null;
            try {
                doc = app.open(new File(pairs[i]));
                var dst = new File(pairs[i + 1]);

                var origW = doc.width.as("px");
                var origH = doc.height.as("px");
                var w = TARGET_WIDTH > 0 ? TARGET_WIDTH : origW;
                var h = TARGET_HEIGHT > 0 ? TARGET_HEIGHT : origH;
                if (TARGET_WIDTH > 0 && TARGET_HEIGHT <= 0) {
                    h = Math.round(origH * TARGET_WIDTH / origW);
                } else if (TARGET_HEIGHT > 0 && TARGET_WIDTH <= 0) {
                    w = Math.round(origW * TARGET_HEIGHT / origH);
                }
                if (TARGET_WIDTH > 0 || TARGET_HEIGHT > 0) {
                    doc.resizeImage(UnitValue(w, "px"), UnitValue(h, "px"), null, ResampleMethod.BICUBIC);
                }
                if (BORDER_CROP > 0) {
                    doc.crop([
                        UnitValue(BORDER_CROP, "px"),
                        UnitValue(BORDER_CROP, "px"),
                        UnitValue(doc.width.as("px") - BORDER_CROP, "px"),
                        UnitValue(doc.height.as("px") - BORDER_CROP, "px")
                    ]);
                }
                applyLevels(doc);

                doc.saveAs(dst, saveOptionsFor(dst), true, Extension.LOWERCASE);
                doc.close(SaveOptions.DONOTSAVECHANGES);
                doc = null;
            } catch (e) {
                if (doc !== null) {
                    try { doc.close(SaveOptions.DONOTSAVECHANGES); } catch (ignored) {}
                }
                throw e;
            }
        }
    } finally {
        app.displayDialogs = savedDialogs;
    }
})();

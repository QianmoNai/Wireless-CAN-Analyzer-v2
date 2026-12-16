package dev.qianmo.canview;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** App-wide accent and appearance rules shared by every channel WebView and the native chrome.
 *  Mirrors accentTokens()/normalizeAppearance() in assets/monitor.js. Colours are 0xRRGGBB ints. */
final class ThemeColors {
    static final String DEFAULT_ACCENT = "#65E6CB";
    static final String[][] APPEARANCE = {
        {"darkSurface", "black", "gray", "tinted"},
        {"radius", "standard", "compact", "round"},
        {"contrast", "standard", "high"},
        {"glass", "off", "light", "strong"},
        {"fontSize", "standard", "small", "large"},
        {"density", "standard", "compact"},
        {"motion", "standard", "reduced"},
    };
    private static final Pattern HEX = Pattern.compile("#[0-9a-fA-F]{6}");

    private ThemeColors() {}

    static String normalizeAccent(String value) {
        return value != null && HEX.matcher(value).matches() ? value.toUpperCase(java.util.Locale.ROOT) : DEFAULT_ACCENT;
    }

    /** Returns canonical JSON holding only known keys and values, defaults filled in. */
    static String normalizeAppearance(String json) {
        StringBuilder out = new StringBuilder("{");
        for (String[] option : APPEARANCE) {
            // option[1] is the plain look; glass starts at 强 (APPEARANCE_DEFAULTS in monitor.js).
            String chosen = "glass".equals(option[0]) ? "strong" : option[1];
            if (json != null) {
                Matcher m = Pattern.compile("\"" + option[0] + "\"\\s*:\\s*\"([a-z]+)\"").matcher(json);
                if (m.find()) for (int i = 1; i < option.length; i++) if (option[i].equals(m.group(1))) chosen = option[i];
            }
            if (out.length() > 1) out.append(',');
            out.append('"').append(option[0]).append("\":\"").append(chosen).append('"');
        }
        return out.append('}').toString();
    }

    static String appearanceValue(String normalizedJson, String key) {
        Matcher m = Pattern.compile("\"" + key + "\":\"([a-z]+)\"").matcher(normalizedJson);
        return m.find() ? m.group(1) : null;
    }

    static int parse(String hex) { return Integer.parseInt(normalizeAccent(hex).substring(1), 16); }

    private static double luminance(int c) {
        double sum = 0;
        double[] weights = {0.2126, 0.7152, 0.0722};
        for (int i = 0; i < 3; i++) {
            double v = ((c >> (16 - 8 * i)) & 255) / 255.0;
            v = v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
            sum += weights[i] * v;
        }
        return sum;
    }

    static double contrast(int a, int b) {
        double x = luminance(a), y = luminance(b);
        return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
    }

    static int mix(int a, int b, double t) {
        int out = 0;
        for (int shift = 16; shift >= 0; shift -= 8) {
            double va = (a >> shift) & 255, vb = (b >> shift) & 255;
            out |= (int) Math.round(va + (vb - va) * t) << shift;
        }
        return out;
    }

    /** Accent darkened/lightened until it reaches the target contrast on the background. */
    static int ink(String accent, int background, double target) {
        int rgb = parse(accent), to = luminance(background) > 0.5 ? 0x000000 : 0xFFFFFF;
        for (int step = 0; step <= 50; step++) {
            int c = mix(rgb, to, step / 50.0);
            if (contrast(c, background) >= target) return c;
        }
        return to;
    }

    /** Window/background colour for the dark theme under the chosen dark-surface option. */
    static int darkBackground(String appearance, String accent) {
        String surface = appearanceValue(appearance, "darkSurface");
        if ("gray".equals(surface)) return 0x1C1C1E;
        if ("tinted".equals(surface)) return mix(0x000000, parse(accent), 0.05);
        return 0x000000;
    }

    /** Strength of the accent wash behind the page (--glass-wash in interface.css); 0 when glass is off. */
    static double glassWash(String appearance) {
        String glass = appearanceValue(appearance, "glass");
        if (glass == null || "off".equals(glass)) return 0;
        if ("high".equals(appearanceValue(appearance, "contrast"))) return 0.22;
        return "strong".equals(glass) ? 0.46 : 0.30;
    }

    // Accent share along the page's top edge at 0, 25, 50, 75 and 100 % of the width, per unit
    // of wash: measured from the radial gradients of html[data-glass] body::before.
    private static final double[] GLASS_TOP_EDGE = {0.80, 0.60, 0, 0, 0.13};

    /** Colours of the native top bar under glass, left to right, evenly spaced, so the bar
     *  continues the accent wash at the top of the page below it. Empty when glass is off. */
    static int[] glassBar(String appearance, String accent, int surface) {
        double wash = glassWash(appearance);
        if (wash <= 0) return new int[0];
        int[] colors = new int[GLASS_TOP_EDGE.length];
        for (int i = 0; i < colors.length; i++) colors[i] = mix(surface, parse(accent), wash * GLASS_TOP_EDGE[i]);
        return colors;
    }

    /** A translucent fill over an opaque background, as drawn. */
    static int composite(int fill, double alpha, int background) { return mix(background, fill, alpha); }

    /** Opacity of the plate (fill) behind texts on the glass bar: the lowest, from lowest up in
     *  steps of 0.05, at which every text reads on it over every bar colour as well as on the
     *  opaque plate, up to 4.5:1. Opaque always qualifies, so text colours never change.
     *  Same rule as plate_alpha() in the desktop app. */
    static double plateAlpha(int[] texts, int fill, int[] colors, double lowest) {
        for (int step = (int) Math.round(lowest * 20); step < 20; step++) {
            double alpha = step / 20.0;
            boolean good = true;
            for (int text : texts) {
                double need = Math.min(4.5, contrast(text, fill)) - 1e-9;
                for (int c : colors) if (contrast(text, composite(fill, alpha, c)) < need) { good = false; break; }
                if (!good) break;
            }
            if (good) return alpha;
        }
        return 1.0;
    }

    /** Selected-chip fill in the dark theme, one step above the background. */
    static int darkRaised(String appearance, String accent) {
        String surface = appearanceValue(appearance, "darkSurface");
        if ("gray".equals(surface)) return 0x2C2C2E;
        if ("tinted".equals(surface)) return mix(0x1C1C1E, parse(accent), 0.08);
        return 0x1C1C1E;
    }
}

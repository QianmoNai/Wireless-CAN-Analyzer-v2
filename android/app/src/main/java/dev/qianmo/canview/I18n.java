package dev.qianmo.canview;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * English text for the Chinese interface strings of the native Android shell.
 *
 * Plain Java (no Android types) so it is host-tested. It reads the shared
 * dictionary assets/i18n_en.js and matches text with the same rules as
 * i18n.js (pages) and desktop/can_scope/i18n.py, so a message reads the same
 * in a native dialog and on a page. Chinese stays the source text: callers keep
 * comparing and sending Chinese/internal values; only display goes through t().
 */
final class I18n {
    static final String AUTO = "auto", ZH = "zh", EN = "en";

    /*
     * Android's java.util.regex runs on ICU and rejects the Unicode character class flag
     * ("Unsupported flags: 256") when the pattern is compiled, so this class failed to
     * load on phones. The two Unicode classes the flag gave are spelled out instead,
     * with the same matches on the JVM and on Android:
     *   WS  = \s under that flag (Unicode White_Space),
     *   DIGIT = \d under that flag (general category Nd).
     * Host test AndroidRegexTest checks both against the flag for every code point.
     */
    static final String WS = "[\\t\\n\\u000B\\f\\r\\u0020\\u0085\\u00A0\\u1680\\u2000-\\u200A\\u2028\\u2029\\u202F\\u205F\\u3000]";
    static final String DIGIT = "\\p{Nd}";
    private static final Pattern CJK = Pattern.compile("[\u3400-\u9fff\uf900-\ufaff]");
    private static final Pattern CJK_RUN = Pattern.compile("[\u3400-\u9fff\uf900-\ufaff]+");
    private static final Pattern DIGIT_TOKEN = Pattern.compile("[A-Za-z0-9_.+\\-:/%#\u00d7]*" + DIGIT + "[A-Za-z0-9_.+\\-:/%#\u00d7]*");
    private static final Pattern SPLIT_COARSE = Pattern.compile(WS + "*[\uff1b\\n]" + WS + "*");
    private static final Pattern SPLIT = Pattern.compile(WS + "*[\uff1a\uff0c\u3002\u3001\uff01\uff1f]" + WS + "*|" + WS + "+\u00b7" + WS + "+|" + WS + "*[\uff08\uff09\u300c\u300d]" + WS + "*");
    // Every clause break at once, for joining neighbouring pieces back into a known sentence.
    private static final Pattern SPLIT_ALL = Pattern.compile(WS + "*[\u3002\uff01\uff1f]" + WS + "+\u00b7" + WS + "+|" + WS + "*[\uff1b\\n]" + WS + "*|" + WS + "*[\uff1a\uff0c\u3002\u3001\uff01\uff1f]" + WS + "*|" + WS + "+\u00b7" + WS + "+|" + WS + "*[\uff08\uff09\u300c\u300d]" + WS + "*");
    private static final int MERGE = 6;
    private static final Pattern LIST_MARK = Pattern.compile(WS + "*[\u3001\uff0c]" + WS + "*");
    private static final Pattern LIST_ONLY = Pattern.compile("[A-Za-z0-9#+\\-]+(?:\\s*[\u3001\uff0c]\\s*[A-Za-z0-9#+\\-]+)+");
    private static final Pattern RAW = Pattern.compile("\u2068[^\u2068\u2069]*\u2069");
    private static final int RAW_BASE = 0xE100, RAW_MAX = 0x1700;
    private static final Pattern PLACEHOLDER = Pattern.compile("\\{s(\\d+)\\}");
    private static final Pattern INDEX = Pattern.compile("\\{(\\d+)\\}");
    private static final Pattern EDGES = Pattern.compile("^(" + WS + "*)(.*?)(" + WS + "*)$", Pattern.DOTALL);
    private static final Map<String, String> SEP_MAP = new HashMap<>();
    static {
        SEP_MAP.put("\uff1a", ": "); SEP_MAP.put("\uff1b", "; "); SEP_MAP.put("\uff0c", ", ");
        SEP_MAP.put("\u3002", ". "); SEP_MAP.put("\u3001", ", "); SEP_MAP.put("\uff01", "! ");
        SEP_MAP.put("\uff1f", "? "); SEP_MAP.put("\uff08", " ("); SEP_MAP.put("\uff09", ") ");
        SEP_MAP.put("\u300c", "\""); SEP_MAP.put("\u300d", "\""); SEP_MAP.put("\u00b7", " \u00b7 ");
    }

    private static final class Rule {
        final int literalLength; final Pattern strict, loose; final String hint, value; final List<Integer> order; final boolean lead;
        Rule(int literalLength, Pattern strict, Pattern loose, String hint, List<Integer> order, String value, boolean lead) {
            this.literalLength = literalLength; this.strict = strict; this.loose = loose;
            this.hint = hint; this.order = order; this.value = value; this.lead = lead;
        }
    }

    private final Map<String, String> exact = new HashMap<>();
    private final Map<String, String> digit = new HashMap<>();
    private final List<Rule> patterns = new ArrayList<>();
    private final LinkedHashMap<String, String> cache = new LinkedHashMap<>();

    /** Builds a translator from the text of i18n_en.js (or a bare JSON object). */
    static I18n fromScript(String script) {
        Map<String, String> dictionary;
        try {
            int marker = script.indexOf("CAN_I18N_EN=");
            int start = script.indexOf('{', Math.max(0, marker));
            dictionary = start < 0 ? new LinkedHashMap<String, String>() : parseObject(script, start);
        } catch (RuntimeException e) {
            dictionary = new LinkedHashMap<>();
        }
        return new I18n(dictionary);
    }

    I18n(Map<String, String> dictionary) {
        for (Map.Entry<String, String> entry : dictionary.entrySet()) {
            String key = entry.getKey(), value = entry.getValue();
            if (value == null || value.isEmpty()) continue;
            Matcher placeholder = PLACEHOLDER.matcher(key);
            if (placeholder.find()) {
                placeholder.reset();
                List<String> literal = new ArrayList<>();
                List<Integer> order = new ArrayList<>();
                int at = 0;
                while (placeholder.find()) {
                    literal.add(key.substring(at, placeholder.start()));
                    order.add(Integer.parseInt(placeholder.group(1)));
                    at = placeholder.end();
                }
                literal.add(key.substring(at));
                StringBuilder joined = new StringBuilder(), strict = new StringBuilder("^"), loose = new StringBuilder("^");
                int length = 0;
                for (int i = 0; i < literal.size(); i++) {
                    String part = literal.get(i);
                    length += part.codePointCount(0, part.length());
                    if (i > 0) {
                        // A value at either end may be empty ("" + "位置为…"); one inside may not.
                        boolean edge = (i == 1 && literal.get(0).isEmpty()) || (i == literal.size() - 1 && part.isEmpty());
                        String lazy = edge ? "*?)" : "+?)";
                        joined.append(' '); strict.append("([^\uff1b\\n]").append(lazy); loose.append("(.").append(lazy);
                    }
                    joined.append(part);
                    if (!part.isEmpty()) { strict.append(Pattern.quote(part)); loose.append(Pattern.quote(part)); }
                }
                strict.append('$'); loose.append('$');
                String hint = "";
                Matcher run = CJK_RUN.matcher(joined);
                while (run.find()) if (run.group().length() > hint.length()) hint = run.group();
                patterns.add(new Rule(length, Pattern.compile(strict.toString(), Pattern.DOTALL),
                    Pattern.compile(loose.toString(), Pattern.DOTALL), hint, order, value, literal.get(0).isEmpty()));
                continue;
            }
            exact.put(key, value);
            List<String> tokens = new ArrayList<>();
            String template = digitTemplate(key, tokens);
            if (tokens.isEmpty() || digit.containsKey(template)) continue;
            String out = value;
            int start = 0;
            boolean complete = true;
            for (int i = 0; i < tokens.size(); i++) {
                int found = out.indexOf(tokens.get(i), start);
                if (found < 0) { complete = false; break; }
                String mark = "{" + i + "}";
                out = out.substring(0, found) + mark + out.substring(found + tokens.get(i).length());
                start = found + mark.length();
            }
            if (complete) digit.put(template, out);
        }
        // Stable sort: longest literal text first, dictionary order otherwise.
        Collections.sort(patterns, (a, b) -> Integer.compare(b.literalLength, a.literalLength));
    }

    /** Display text in English; text without Chinese is returned unchanged. */
    synchronized String t(String text) {
        if (text == null || !CJK.matcher(text).find()) return text;
        String out = cache.get(text);
        if (out == null) {
            out = translate(text);
            if (cache.size() > 4000) cache.clear();
            cache.put(text, out);
        }
        return out;
    }

    /** Marks user data (a file or device name) so that t() leaves it as it is. */
    static String raw(Object value) {
        return "\u2068" + String.valueOf(value).replace("\u2068", "").replace("\u2069", "") + "\u2069";
    }

    /** Removes the raw() marks before text is shown. */
    static String stripRaw(String text) {
        return text == null ? null : text.replace("\u2068", "").replace("\u2069", "");
    }

    private String translate(String text) {
        if (text == null || !CJK.matcher(text).find()) return text;
        if (text.indexOf('\u2068') >= 0) {
            List<String> kept = new ArrayList<>();
            Matcher m = RAW.matcher(text);
            StringBuilder masked = new StringBuilder();
            int at = 0;
            while (m.find()) {
                masked.append(text, at, m.start());
                if (kept.size() < RAW_MAX) {
                    kept.add(m.group());
                    masked.append((char) (RAW_BASE + kept.size() - 1));
                } else {
                    masked.append(m.group());
                }
                at = m.end();
            }
            masked.append(text.substring(at));
            if (!kept.isEmpty()) {
                if (!CJK.matcher(masked).find()) return text;
                String plain = plain(masked.toString());
                StringBuilder out = new StringBuilder(plain.length());
                for (int i = 0; i < plain.length(); i++) {
                    char c = plain.charAt(i);
                    int index = c - RAW_BASE;
                    out.append(index >= 0 && index < kept.size() ? kept.get(index) : String.valueOf(c));
                }
                return out.toString();
            }
        }
        return plain(text);
    }

    private String plain(String text) {
        Matcher edges = EDGES.matcher(text);
        if (!edges.matches()) return text;
        return edges.group(1) + core(edges.group(2)) + edges.group(3);
    }

    private static String digitTemplate(String text, List<String> tokens) {
        Matcher m = DIGIT_TOKEN.matcher(text);
        StringBuilder out = new StringBuilder();
        int at = 0;
        while (m.find()) {
            out.append(text, at, m.start()).append('{').append(tokens.size()).append('}');
            tokens.add(m.group());
            at = m.end();
        }
        return out.append(text.substring(at)).toString();
    }

    private String pattern(String core, boolean strictMode) {
        for (Rule rule : patterns) {
            if (!rule.hint.isEmpty() && !core.contains(rule.hint)) continue;
            Matcher m = (strictMode ? rule.strict : rule.loose).matcher(core);
            if (!m.matches()) continue;
            Matcher p = PLACEHOLDER.matcher(rule.value);
            StringBuilder out = new StringBuilder();
            int at = 0;
            while (p.find()) {
                out.append(rule.value, at, p.start());
                int index = rule.order.indexOf(Integer.parseInt(p.group(1)));
                out.append(index >= 0 ? fill(m.group(index + 1)) : p.group());
                at = p.end();
            }
            out.append(rule.value.substring(at));
            boolean empty = false;
            for (int g = 1; g <= m.groupCount(); g++) empty |= m.group(g).isEmpty();
            return empty ? tidyEmpty(out.toString(), rule.lead && m.group(1).isEmpty()) : out.toString();
        }
        return null;
    }

    /** An empty value at an end leaves its spacing behind: " position is…" becomes "Position is…". */
    private static String tidyEmpty(String text, boolean lead) {
        String out = text.replaceAll("[ \\t]{2,}", " ").replaceAll("^[\\s\u00b7]+|[\\s\u00b7]+$", "");
        return lead && !out.isEmpty() ? out.substring(0, 1).toUpperCase(Locale.ROOT) + out.substring(1) : out;
    }

    /**
     * A spliced-in value keeps its own spelling (a file name such as "fw、a.bin"
     * stays as it is); only a translated value, or a plain list such as "1、2",
     * gets English list commas.
     */
    private String fill(String value) {
        String out = translate(value);
        if (CJK.matcher(out).find()) return out;
        return !out.equals(value) || LIST_ONLY.matcher(value).matches() ? LIST_MARK.matcher(out).replaceAll(", ") : out;
    }

    private String core(String core) {
        if (!CJK.matcher(core).find()) return core;
        String found = exact.get(core);
        if (found != null) return found;
        List<String> tokens = new ArrayList<>();
        String template = digitTemplate(core, tokens);
        if (!tokens.isEmpty()) {
            found = digit.get(template);
            if (found != null) {
                Matcher m = INDEX.matcher(found);
                StringBuilder out = new StringBuilder();
                int at = 0;
                while (m.find()) {
                    int i = Integer.parseInt(m.group(1));
                    out.append(found, at, m.start()).append(i < tokens.size() ? tokens.get(i) : m.group());
                    at = m.end();
                }
                return out.append(found.substring(at)).toString();
            }
        }
        found = pattern(core, true);
        if (found != null) return found;
        String split = split(core);
        if (!CJK.matcher(split).find()) return split;
        found = pattern(core, false);
        if (found != null && !CJK.matcher(found).find()) return found;
        // A known sentence that holds a clause break of its own, joined to other
        // pieces: "已识别 v2 C5 · v1 通信协议兼容 · 双路 CAN".
        String merged = merge(core);
        return merged != null ? merged : split;
    }

    /** Dictionary text for a whole piece (exact or with its numbers), else null. */
    private String known(String text) {
        String found = exact.get(text);
        if (found != null) return found;
        List<String> tokens = new ArrayList<>();
        String template = digitTemplate(text, tokens);
        if (tokens.isEmpty()) return null;
        found = digit.get(template);
        if (found == null) return null;
        Matcher m = INDEX.matcher(found);
        StringBuilder out = new StringBuilder();
        int at = 0;
        while (m.find()) {
            int i = Integer.parseInt(m.group(1));
            out.append(found, at, m.start()).append(i < tokens.size() ? tokens.get(i) : m.group());
            at = m.end();
        }
        return out.append(found.substring(at)).toString();
    }

    private String merge(String core) {
        List<String> parts = splitKeep(SPLIT_ALL, core);
        if (parts.size() < 5) return null;
        List<String> pieces = new ArrayList<>();
        boolean joinedAny = false;
        for (int i = 0; i < parts.size(); ) {
            if (i % 2 == 1) { pieces.add(parts.get(i)); i++; continue; }
            boolean hit = false;
            for (int j = Math.min(parts.size() - 1, i + 2 * (MERGE - 1)); j > i; j -= 2) {
                StringBuilder b = new StringBuilder();
                for (int k = i; k <= j; k++) b.append(parts.get(k));
                String joined = strip(b.toString());
                String found = known(joined);
                // A sentence's own full stop may sit in the break that follows it: "…固件。 · 双路 CAN".
                String next = j + 1 < parts.size() ? LEADING.matcher(parts.get(j + 1)).replaceFirst("") : "";
                String end = next.isEmpty() ? "" : next.substring(0, 1);
                if (found == null && (end.equals("\u3002") || end.equals("\uff01") || end.equals("\uff1f"))) {
                    found = known(joined + end);
                    if (found != null) parts.set(j + 1, next.substring(1));
                }
                if (found != null) { pieces.add(found); i = j + 1; joinedAny = true; hit = true; break; }
            }
            if (!hit) { pieces.add(translate(parts.get(i))); i++; }
        }
        if (!joinedAny) return null;
        String out = assemble(pieces);
        return CJK.matcher(out).find() ? null : out;
    }

    /** Like Python re.split with one capture group: parts at even, separators at odd positions. */
    private static List<String> splitKeep(Pattern pattern, String text) {
        List<String> parts = new ArrayList<>();
        Matcher m = pattern.matcher(text);
        int at = 0;
        while (m.find()) {
            if (m.end() == m.start()) continue;
            parts.add(text.substring(at, m.start()));
            parts.add(m.group());
            at = m.end();
        }
        parts.add(text.substring(at));
        return parts;
    }

    private String split(String core) {
        List<String> parts = splitKeep(SPLIT_COARSE, core);
        if (parts.size() == 1) parts = splitKeep(SPLIT, core);
        if (parts.size() == 1) return core;
        for (int i = 0; i < parts.size(); i += 2) parts.set(i, translate(parts.get(i)));
        return assemble(parts);
    }

    /** Join translated pieces (even places) with English forms of the breaks between them. */
    private static String assemble(List<String> parts) {
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < parts.size(); i++) {
            String part = parts.get(i);
            if (i % 2 == 0) { out.append(part); continue; }
            String mark = strip(part);
            int lines = 0;
            for (int c = 0; c < part.length(); c++) if (part.charAt(c) == '\n') lines++;
            if (mark.isEmpty()) {
                out.append(lines > 0 ? repeat("\n", lines) : part);
            } else {
                String mapped = SEP_MAP.containsKey(mark) ? SEP_MAP.get(mark) : part;
                out.append(lines > 0 ? rstrip(mapped) + repeat("\n", lines) : mapped);
            }
        }
        String text = out.toString();
        text = text.replaceAll(" +([,.;:!?)])", "$1");
        text = text.replaceAll("\\( +", "(");
        text = text.replaceAll("[ \\t]{2,}", " ");
        text = text.replaceAll("[ \\t]+\\n", "\n");
        text = text.replaceAll("\\n[ \\t]+", "\n");
        return strip(text);
    }

    private static final Pattern LEADING = Pattern.compile("^" + WS + "+"), TRAILING = Pattern.compile(WS + "+$");
    private static String strip(String s) { return rstrip(LEADING.matcher(s).replaceFirst("")); }
    private static String rstrip(String s) { return TRAILING.matcher(s).replaceFirst(""); }
    private static String repeat(String s, int n) { StringBuilder b = new StringBuilder(); for (int i = 0; i < n; i++) b.append(s); return b.toString(); }

    // ---------------------------------------------------------------- language choice
    static String normalizePreference(String value) { return ZH.equals(value) || EN.equals(value) ? value : AUTO; }

    /** "zh" for a Chinese system locale (any script or region), otherwise "en". */
    static String systemLanguage(Locale locale) {
        String language = locale == null ? "" : locale.getLanguage();
        return "zh".equalsIgnoreCase(language) ? ZH : language == null || language.isEmpty() ? ZH : EN;
    }

    static String resolve(String preference, String system) {
        String p = normalizePreference(preference);
        return AUTO.equals(p) ? (EN.equals(system) ? EN : ZH) : p;
    }

    // ---------------------------------------------------------------- minimal JSON (flat object of strings)
    static Map<String, String> parseObject(String s, int at) {
        Map<String, String> out = new LinkedHashMap<>();
        int[] pos = {at};
        expect(s, pos, '{');
        skip(s, pos);
        if (s.charAt(pos[0]) == '}') return out;
        while (true) {
            skip(s, pos);
            String key = string(s, pos);
            skip(s, pos);
            expect(s, pos, ':');
            skip(s, pos);
            out.put(key, string(s, pos));
            skip(s, pos);
            char c = s.charAt(pos[0]++);
            if (c == '}') return out;
            if (c != ',') throw new IllegalArgumentException("JSON: expected , or } at " + (pos[0] - 1));
        }
    }

    private static void skip(String s, int[] pos) { while (Character.isWhitespace(s.charAt(pos[0]))) pos[0]++; }

    private static void expect(String s, int[] pos, char c) {
        if (s.charAt(pos[0]) != c) throw new IllegalArgumentException("JSON: expected " + c + " at " + pos[0]);
        pos[0]++;
    }

    private static String string(String s, int[] pos) {
        expect(s, pos, '"');
        StringBuilder out = new StringBuilder();
        while (true) {
            char c = s.charAt(pos[0]++);
            if (c == '"') return out.toString();
            if (c != '\\') { out.append(c); continue; }
            char e = s.charAt(pos[0]++);
            switch (e) {
                case 'n': out.append('\n'); break;
                case 't': out.append('\t'); break;
                case 'r': out.append('\r'); break;
                case 'b': out.append('\b'); break;
                case 'f': out.append('\f'); break;
                case 'u': out.append((char) Integer.parseInt(s.substring(pos[0], pos[0] + 4), 16)); pos[0] += 4; break;
                default: out.append(e);
            }
        }
    }
}

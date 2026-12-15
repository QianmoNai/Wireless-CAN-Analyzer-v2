package dev.qianmo.canview;

import java.io.File;
import java.lang.reflect.Field;
import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import java.util.stream.Stream;

/**
 * Regular expressions in the Android app must compile on Android, not only on the JVM.
 *
 * Android's java.util.regex is backed by ICU. Its Pattern.compile throws for
 * Pattern.CANON_EQ and for any flag outside the set below ("Unsupported flags: 256"
 * for UNICODE_CHARACTER_CLASS), and ICU has no (?U) inline flag. The host JVM accepts
 * all of them, so the host tests alone passed while the app crashed on start on a phone.
 */
public class AndroidRegexTest {
    static void check(boolean ok, String what) { if (!ok) throw new AssertionError(what); }

    /** Flags that Android's (ICU) Pattern.compile accepts. */
    static final int ANDROID_FLAGS = Pattern.CASE_INSENSITIVE | Pattern.COMMENTS | Pattern.DOTALL
        | Pattern.LITERAL | Pattern.MULTILINE | Pattern.UNICODE_CASE | Pattern.UNIX_LINES;

    static final Path JAVA_SRC = Paths.get("android/app/src/main/java/dev/qianmo/canview");

    public static void main(String[] args) throws Exception {
        sameMatchesAsTheFlag();
        int fields = compiledPatternsUseAndroidFlags();
        int files = sourcesAvoidUnsupportedFlags();
        System.out.println("PASS: I18n's Unicode classes match the JVM flag for every code point; "
            + fields + " compiled patterns and " + files + " Android sources use only flags Android accepts.");
    }

    /** I18n.WS and I18n.DIGIT keep exactly what \s and \d matched under UNICODE_CHARACTER_CLASS. */
    static void sameMatchesAsTheFlag() {
        int flag = Pattern.UNICODE_CHARACTER_CLASS;
        Pattern oldSpace = Pattern.compile("\\s", flag), newSpace = Pattern.compile(I18n.WS);
        Pattern oldDigit = Pattern.compile("\\d", flag), newDigit = Pattern.compile(I18n.DIGIT);
        Matcher os = oldSpace.matcher(""), ns = newSpace.matcher(""), od = oldDigit.matcher(""), nd = newDigit.matcher("");
        int spaces = 0, digits = 0;
        for (int cp = 0; cp <= Character.MAX_CODE_POINT; cp++) {
            String s = new String(Character.toChars(cp));
            boolean space = os.reset(s).matches(), digit = od.reset(s).matches();
            check(space == ns.reset(s).matches(), String.format("whitespace U+%04X", cp));
            check(digit == nd.reset(s).matches(), String.format("digit U+%04X", cp));
            if (space) spaces++;
            if (digit) digits++;
        }
        // Guards against both sides matching nothing (e.g. a broken WS string).
        check(spaces >= 25 && digits >= 600, "classes not empty: " + spaces + " spaces, " + digits + " digits");
        check(newSpace.matcher("　").matches() && newSpace.matcher(" ").matches() && !newSpace.matcher("​").matches(), "ideographic and no-break space");
        check(newDigit.matcher("１").matches() && newDigit.matcher("٣").matches() && !newDigit.matcher("①").matches(), "full-width and Arabic-Indic digits");
    }

    /** Every static Pattern in the host-compiled helpers, I18n first, has only Android flags. */
    static int compiledPatternsUseAndroidFlags() throws Exception {
        List<String> names;
        try (Stream<Path> files = Files.list(JAVA_SRC)) {
            names = files.map(p -> p.getFileName().toString()).filter(n -> n.endsWith(".java"))
                .map(n -> n.substring(0, n.length() - 5)).sorted().collect(Collectors.toList());
        }
        check(names.contains("I18n"), "I18n source found");
        int count = 0;
        boolean sawI18n = false;
        for (String name : names) {
            Class<?> type;
            try {
                // Loading runs the static initializers, which compile the patterns, as on a phone.
                type = Class.forName("dev.qianmo.canview." + name);
            } catch (ClassNotFoundException | NoClassDefFoundError notHostCompiled) {
                continue; // needs android.jar; the source scan below covers it
            }
            sawI18n |= name.equals("I18n");
            for (Field field : type.getDeclaredFields()) {
                if (!Modifier.isStatic(field.getModifiers()) || field.getType() != Pattern.class) continue;
                field.setAccessible(true);
                Pattern pattern = (Pattern) field.get(null);
                int extra = pattern.flags() & ~ANDROID_FLAGS;
                check(extra == 0, name + "." + field.getName() + " uses flags Android rejects: " + extra);
                check(!inlineUnicodeClass(pattern.pattern()), name + "." + field.getName() + " uses (?U)");
                count++;
            }
        }
        check(sawI18n && count >= 15, "I18n patterns checked (" + count + ")");
        return count;
    }

    /** No Android source, host-compiled or not, names an unsupported flag. */
    static int sourcesAvoidUnsupportedFlags() throws Exception {
        List<Path> sources = new ArrayList<>();
        try (Stream<Path> files = Files.walk(Paths.get("android/app/src/main/java"))) {
            files.filter(p -> p.toString().endsWith(".java")).forEach(sources::add);
        }
        check(!sources.isEmpty(), "Android sources found");
        for (Path source : sources) {
            String text = new String(Files.readAllBytes(source), StandardCharsets.UTF_8);
            String where = source.toString().replace(File.separatorChar, '/');
            check(!text.contains("UNICODE_CHARACTER_CLASS"), where + " uses Pattern.UNICODE_CHARACTER_CLASS (Android: Unsupported flags: 256)");
            check(!text.contains("CANON_EQ"), where + " uses Pattern.CANON_EQ (unsupported on Android)");
            check(!inlineUnicodeClass(text), where + " uses the inline (?U) flag (unsupported on Android)");
        }
        // The check itself catches what crashed the phone.
        check(inlineUnicodeClass("x(?U)\\\\s") && inlineUnicodeClass("(?iU:a)") && !inlineUnicodeClass("(?i)a"), "inline flag check");
        return sources.size();
    }

    private static final Pattern INLINE_U = Pattern.compile("\\(\\?[a-zA-Z]*U[a-zA-Z-]*[):]");
    static boolean inlineUnicodeClass(String text) { return INLINE_U.matcher(text).find(); }
}

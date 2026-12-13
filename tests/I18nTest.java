package dev.qianmo.canview;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;

/** The Android translator gives the same English as i18n.js and desktop i18n.py (shared samples). */
public class I18nTest {
    static void check(boolean ok, String what) { if (!ok) throw new AssertionError(what); }

    public static void main(String[] args) throws Exception {
        String script = new String(Files.readAllBytes(Paths.get("android/app/src/main/assets/i18n_en.js")), StandardCharsets.UTF_8);
        String samples = new String(Files.readAllBytes(Paths.get("tests/i18n_samples.json")), StandardCharsets.UTF_8);
        I18n i18n = I18n.fromScript(script);
        Map<String, String> dictionary = I18n.parseObject(script, script.indexOf('{', script.indexOf("CAN_I18N_EN=")));
        check(dictionary.size() > 1000, "dictionary loaded");
        for (Map.Entry<String, String> sample : I18n.parseObject(samples, samples.indexOf('{')).entrySet()) {
            String out = i18n.t(sample.getKey());
            check(out.equals(sample.getValue()), "sample " + sample.getKey() + " -> " + out);
        }
        // Values marked raw() (file names, device names) keep their spelling; the marks are stripped for display.
        check(I18n.stripRaw(i18n.t("安装包：" + I18n.raw("fw、保存.zip") + "，未知大小")).equals("Package: fw、保存.zip, Unknown size"), "raw file name");
        check(I18n.stripRaw(i18n.t(I18n.raw("保存"))).equals("保存"), "raw value");
        // Every entry, with its values filled in, comes out without Chinese.
        for (String key : dictionary.keySet()) {
            for (String fill : new String[]{"12", "abc"}) {
                String out = i18n.t(key.replaceAll("\\{s\\d+\\}", fill));
                check(!out.matches("(?s).*[㐀-鿿].*"), "untranslated " + key + " -> " + out);
            }
        }
        Map<String, String> tiny = new LinkedHashMap<>();
        tiny.put("设备 {s0}", "Device {s0}");
        check(new I18n(tiny).t("设备 7").equals("Device 7"), "placeholder pattern");
        check(I18n.fromScript("broken").t("保存").equals("保存"), "bad dictionary keeps Chinese");
        check(i18n.t(null) == null && i18n.t("ok").equals("ok"), "non-Chinese passes through");
        check(I18n.normalizePreference("en").equals("en") && I18n.normalizePreference("fr").equals("auto"), "preference");
        check(I18n.systemLanguage(Locale.SIMPLIFIED_CHINESE).equals("zh") && I18n.systemLanguage(Locale.TRADITIONAL_CHINESE).equals("zh"), "Chinese system");
        check(I18n.systemLanguage(Locale.GERMANY).equals("en") && I18n.systemLanguage(Locale.US).equals("en"), "other system languages use English");
        check(I18n.resolve("auto", "en").equals("en") && I18n.resolve("zh", "en").equals("zh") && I18n.resolve("auto", "zh").equals("zh"), "resolve");
        System.out.println("PASS: Android translator matches the shared samples; all dictionary entries translate; language choice resolves.");
    }
}

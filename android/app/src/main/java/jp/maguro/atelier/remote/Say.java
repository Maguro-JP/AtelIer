package jp.maguro.atelier.remote;

import java.util.Locale;

/** 画面の言葉。スマホの言語が日本語なら日本語、ほかは英語で出す（つなぐ前の画面なので、PC の設定はまだ分からない） */
final class Say {
    private Say() {}

    static String in(String japanese, String english) {
        return "ja".equals(Locale.getDefault().getLanguage()) ? japanese : english;
    }
}

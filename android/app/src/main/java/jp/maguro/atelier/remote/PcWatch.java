package jp.maguro.atelier.remote;

/**
 * 開いたままのページの PC が、今も同じ住所にいるかを数える。ページは届かなくなっても同じ住所へ聞き続けるだけなので、
 * PC の住所やポートが替わると、アプリを閉じて開き直すまでつながらなかった（探し直すのは、ページそのものを開けないときだけだった）。
 * 1 度つながったページだけを見て、続けて LOST_AFTER 回届かなかったら探し始める。一時の途切れでは探さない。
 * Company のページや、まだ 1 度も届いていないページは数えない。
 * Android に依らない Java だけで書き、手元の javac と java で試せるようにする（tests/test_android_pc_watch.py）。
 */
final class PcWatch {
    static final int EVERY_MS = 5_000;     // 確かめる間隔。画面に出ている間だけ回す
    static final int LOST_AFTER = 3;       // 続けてこの回数届かなければ、住所が替わったとみて探す
    static final int AGAIN_AFTER = 6;      // 見つからない間、この回数ごとに探し直す（同じ名前の PC は 1 回の探しで 1 度しか届かない）

    /** step の答え */
    static final int NOTHING = 0;
    static final int SEARCH = 1;   // 探す（探し直す）
    static final int BACK = 2;     // 元の住所に戻った。探すのをやめ、ページは開き直さない

    private boolean known;
    private int misses;

    /** ページを開いた。前のページの数は持ち越さない */
    void opened() {
        known = false;
        misses = 0;
    }

    int step(boolean reached) {
        if (reached) {
            boolean lost = misses >= LOST_AFTER;
            known = true;
            misses = 0;
            return lost ? BACK : NOTHING;
        }
        if (!known) {
            return NOTHING;
        }
        misses++;
        int over = misses - LOST_AFTER;
        return over >= 0 && over % AGAIN_AFTER == 0 ? SEARCH : NOTHING;
    }
}

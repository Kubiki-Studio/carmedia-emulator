package com.carmedia.limesh;

import java.text.SimpleDateFormat;
import java.util.Date;

/** Лог, который одинаково работает на десктопе и в Android (через подменяемый sink). */
public final class Log {

    public interface Sink { void write(int level, String msg, Throwable t); }

    public static final int DEBUG = 0, INFO = 1, WARN = 2, ERROR = 3;
    public static volatile int level = INFO;
    public static volatile Sink sink = new Sink() {
        private final SimpleDateFormat fmt = new SimpleDateFormat("HH:mm:ss.SSS");
        public void write(int lv, String msg, Throwable t) {
            String tag = lv == DEBUG ? "D" : lv == INFO ? "I" : lv == WARN ? "W" : "E";
            synchronized (this) {
                System.out.println(fmt.format(new Date()) + " " + tag + " " + msg);
                if (t != null) t.printStackTrace(System.out);
            }
        }
    };

    private Log() {}

    public static void d(String m) { if (level <= DEBUG) sink.write(DEBUG, m, null); }
    public static void i(String m) { if (level <= INFO)  sink.write(INFO,  m, null); }
    public static void w(String m) { if (level <= WARN)  sink.write(WARN,  m, null); }
    public static void e(String m, Throwable t) { if (level <= ERROR) sink.write(ERROR, m, t); }
}

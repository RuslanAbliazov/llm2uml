package com.example.foundation;

public class Utils {
    public static final String DEFAULT = "default";

    public static String format(String input) {
        return input.trim();
    }

    public static String format(Object obj) {
        return obj.toString();
    }
}
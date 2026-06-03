package com.example.app;

import com.example.entities.CyclicA;

public class CyclicB {
    private CyclicA a;

    public void method(CyclicA a) {
        this.a = a;
    }
}
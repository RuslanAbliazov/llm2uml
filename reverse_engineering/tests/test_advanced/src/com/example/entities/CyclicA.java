package com.example.entities;

import com.example.app.CyclicB;

public class CyclicA {
    private CyclicB b;

    public void method(CyclicB b) {
        this.b = b;
    }
}
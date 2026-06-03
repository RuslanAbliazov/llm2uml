package com.test.service;

import com.test.domain.KeyType;
import com.test.domain.ValueType;
import com.test.util.Container;

import java.util.Map;

/**
 * TEST CASE 5 — cross-package generic arguments.
 *
 * All type arguments (KeyType, ValueType) come from com.test.domain,
 * and Container comes from com.test.util.
 * This verifies that NormalizeTypes correctly resolves short names
 * inside type3_arguments to fully-qualified names via imports.
 *
 * Expected edges FROM CrossPackageGenericTest:
 *
 *   field:  Container<KeyType, ValueType> crossField
 *   -> Association to com.test.util.Container        (via type)
 *   -> Association to com.test.domain.KeyType        (via type3_arguments[0]) ← NEW + normalized
 *   -> Association to com.test.domain.ValueType      (via type3_arguments[1]) ← NEW + normalized
 *
 *   method: void crossMethod(Map<KeyType, ValueType> param)
 *   -> Dependency(PARAMETER_TYPE)             to Map
 *   -> Dependency(GENERIC_PARAMETER_TYPE_ARG) to com.test.domain.KeyType   ← NEW + normalized
 *   -> Dependency(GENERIC_PARAMETER_TYPE_ARG) to com.test.domain.ValueType ← NEW + normalized
 */
public interface CrossPackageGenericTest {

    // Case 5a: field with cross-package generic args
    public Container<KeyType, ValueType> crossField = null;

    // Case 5b: method parameter with cross-package generic args
    public void crossMethod(Map<KeyType, ValueType> param) {
    }
}

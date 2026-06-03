package com.test.service;

import com.test.domain.KeyType;
import com.test.domain.ValueType;
import com.test.domain.ExtraType;
import com.test.util.Container;

import java.util.Map;
import java.util.List;

/**
 * TEST CASES for field-level generic type arguments.
 *
 * Expected edges (Associations) FROM FieldGenericTest:
 *
 * Case 1 — three-argument generic field:
 *   tripleField : Container<KeyType, ValueType, ExtraType>
 *   -> Association to Container          (via type)
 *   -> Association to KeyType            (via type3_arguments[0])
 *   -> Association to ValueType          (via type3_arguments[1])
 *   -> Association to ExtraType          (via type3_arguments[2])  ← NEW
 *
 * Case 2 — nested generic field:
 *   nestedField : Map<KeyType, List<ValueType>>
 *   -> Association to KeyType            (via type3_arguments[0])
 *   -> Association to List               (via type3_arguments[1])
 *   -> Association to ValueType          (via type3_arguments[2]) ← NEW (recursive)
 *
 * Case 6 — plain field, no generics:
 *   plainField : KeyType
 *   -> Association to KeyType            (via type)
 *   NO extra edges expected
 */
public interface FieldGenericTest {

    // Case 1: plain three-argument generic
    public Container<KeyType, ValueType> tripleField = null;

    // Case 2: nested generic Map<K, List<V>>
    public Map<KeyType, List<ValueType>> nestedField = null;

    // Case 6: plain non-generic field — sanity check (no extra edges)
    public KeyType plainField = null;
}

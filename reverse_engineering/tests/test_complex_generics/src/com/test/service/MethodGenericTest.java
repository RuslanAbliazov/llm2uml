package com.test.service;

import com.test.domain.KeyType;
import com.test.domain.ValueType;
import com.test.domain.ExtraType;
import com.test.util.Container;

import java.util.Map;
import java.util.List;

/**
 * TEST CASES for method parameter and local variable generic type arguments.
 *
 * Expected edges (Dependencies) FROM MethodGenericTest:
 *
 * Case 3 — generic method parameter:
 *   processContainer(Container<KeyType, ValueType> input)
 *   -> Dependency(PARAMETER_TYPE)      to Container
 *   -> Dependency(GENERIC_PARAMETER_TYPE_ARG) to KeyType    ← NEW
 *   -> Dependency(GENERIC_PARAMETER_TYPE_ARG) to ValueType  ← NEW
 *
 * Case 3b — nested generic method parameter:
 *   processMap(Map<KeyType, List<ValueType>> data)
 *   -> Dependency(PARAMETER_TYPE)      to Map
 *   -> Dependency(GENERIC_PARAMETER_TYPE_ARG) to KeyType    ← NEW
 *   -> Dependency(GENERIC_PARAMETER_TYPE_ARG) to List       ← NEW
 *   -> Dependency(GENERIC_PARAMETER_TYPE_ARG) to ValueType  ← NEW (recursive)
 *
 * Case 4 — generic local variable:
 *   Container<KeyType, ExtraType> local = ...
 *   -> Dependency(LOCAL_VARIABLE_TYPE)          to Container
 *   -> Dependency(GENERIC_LOCAL_VARIABLE_TYPE_ARG) to KeyType   ← NEW
 *   -> Dependency(GENERIC_LOCAL_VARIABLE_TYPE_ARG) to ExtraType ← NEW
 *
 * Case 4b — nested generic local variable:
 *   Map<KeyType, List<ExtraType>> localMap = ...
 *   -> Dependency(GENERIC_LOCAL_VARIABLE_TYPE_ARG) to KeyType   ← NEW
 *   -> Dependency(GENERIC_LOCAL_VARIABLE_TYPE_ARG) to List      ← NEW
 *   -> Dependency(GENERIC_LOCAL_VARIABLE_TYPE_ARG) to ExtraType ← NEW (recursive)
 */
public class MethodGenericTest {

    // Case 3: generic parameter — two type args
    public void processContainer(Container<KeyType, ValueType> input) {
    }

    // Case 3b: nested generic parameter
    public void processMap(Map<KeyType, List<ValueType>> data) {
    }

    // Case 4 + 4b: generic local variables
    public void buildLocals() {
        Container<KeyType, ExtraType> local = null;
        Map<KeyType, List<ExtraType>> localMap = null;
    }
}

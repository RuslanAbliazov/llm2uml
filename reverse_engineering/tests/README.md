# reverse_engineering/tests

Correctness tests for the Java RE tool. Each test case consists of Java source
files and a `gold.json` file with the expected edges.

## Running

```bash
# Run all tests
python reverse_engineering/tests/run_tests.py

# Run a specific test case
python reverse_engineering/tests/run_tests.py --test test_advanced

# Compare only dependency edges
python reverse_engineering/tests/run_tests.py --edge-type Dependency

# Print all edges even when a test passes
python reverse_engineering/tests/run_tests.py --verbose
```

## Test cases

### `test_basic/`

Single-package project (`demo`) with five classes: `Alpha`, `Beta`, `Gamma`,
`Delta`, `Epsilon`.

Covers:
- Field association (`Alpha` -> `Beta`).
- Method return type dependency.
- Generic return type dependency (`List<Gamma>`).
- Method parameter dependency.
- Generic parameter dependency (`List<Epsilon>`).
- Local variable dependency.
- Generic local variable dependency.
- Inner class resolution (`Alpha.InnerAlpha`, `Gamma.InnerGamma.InnerInnerGamma`).

### `test_advanced/`

Multi-package project under `com.example` with three sub-packages:
`entities`, `app`, `foundation`.

Covers:
- Cross-package type resolution.
- Cyclic dependencies (`CyclicA` <-> `CyclicB`).
- Generic interfaces (`Repository<T>` -> concrete types).
- Enum type dependencies (`EnumStatus`).
- All dependency subtypes: RETURN_TYPE, PARAMETER_TYPE, LOCAL_VARIABLE_TYPE,
  GENERIC_PARAMETER_TYPE, GENERIC_LOCAL_VARIABLE_TYPE, GENERIC_RETURN_TYPE.

### `test_complex_generics/`

Multi-level generic types in classes. Tests that the parser recursively
resolves `Map<K, List<V>>` and `Container<K, V>` type arguments in:
- Field declarations.
- Method parameters.
- Local variables.

### `test_complex_generics_interface/`

Same as `test_complex_generics` but using interfaces (not classes). Tests that
interface method signatures with generic parameters are parsed correctly.

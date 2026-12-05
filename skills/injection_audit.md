# SQL & Command Injection

User input interpreted as code.

## Look for
- SQL built by concatenation, f-strings or template literals.
- `os.system`, `subprocess(..., shell=True)`, `child_process.exec` with dynamic input.
- `eval`, `exec`, `new Function`, unsafe deserialization (`pickle`, `yaml.load`).
- NoSQL queries that accept raw request objects.

## Recommended fix
Use parameterized queries or an ORM, pass command arguments as lists without a shell, and never evaluate user input.

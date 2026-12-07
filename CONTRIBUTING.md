# Contributing

Every rule here started as something that went wrong once. New rules come in the same way.

## Report a burn or a false alarm

Use the two issue forms. Give the exact command or sentence, with every secret removed. A confirmed case becomes a test.

## Send a change

1. Fork the repository and create a branch.
2. Run the tests:

```bash
python3 -B -m unittest discover -s tests
```

3. A new rule needs two tests: one case it must stop, and one harmless case it must let through.
4. Keep it free of dependencies outside the Python standard library.
5. Open the pull request and say what burn the rule comes from.

## What is not accepted

- A rule for something that has not gone wrong yet.
- A rule that sends anything off the machine.

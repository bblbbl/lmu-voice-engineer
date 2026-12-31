ifeq ($(OS),Windows_NT)
PYTHON ?= .venv/Scripts/python
else
PYTHON ?= .venv/bin/python
endif

# Options for the program: make run ARGS="--language en"
.PHONY: run
run:
	$(PYTHON) -m voice_engineer $(ARGS)

.PHONY: test
test:
	$(PYTHON) -m unittest discover tests

.PHONY: coverage
coverage:
	$(PYTHON) -m coverage erase
	$(PYTHON) -m coverage run -m unittest discover tests
	$(PYTHON) -m coverage combine
	$(PYTHON) -m coverage report

# Checks what CI does.
.PHONY: lint
lint:
	$(PYTHON) -m ruff check
	$(PYTHON) -m ruff format --check

# Fixes what can be fixed automatically.
.PHONY: format
format:
	$(PYTHON) -m ruff check --fix
	$(PYTHON) -m ruff format

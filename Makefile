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

.PHONY: help install install-dev format lint type-check test clean

help:
	@echo "Available commands:"
	@echo "  make install       - Install package dependencies"
	@echo "  make install-dev   - Install package and dev dependencies"
	@echo "  make format        - Format code with black and isort"
	@echo "  make lint          - Run linting checks (flake8, pylint)"
	@echo "  make type-check    - Run type checking with mypy"
	@echo "  make test          - Run tests with pytest"
	@echo "  make clean         - Remove build artifacts and cache files"

install:
	pip install -r requirements.txt

install-dev:
	pip install -r requirements.txt
	pip install -r requirements-dev.txt
	pip install -e .

format:
	@echo "Running black..."
	black src/ tests/
	@echo "Running isort..."
	isort src/ tests/

lint:
	@echo "Running flake8..."
	flake8 src/ tests/
	@echo "Running pylint..."
	pylint src/

type-check:
	@echo "Running mypy..."
	mypy src/

test:
	@echo "Running pytest..."
	pytest

clean:
	rm -rf build/
	rm -rf dist/
	rm -rf *.egg-info
	rm -rf .pytest_cache/
	rm -rf .mypy_cache/
	rm -rf htmlcov/
	rm -rf .coverage
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete

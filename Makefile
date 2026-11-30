.PHONY: help check

help:
	@echo "make check   Check facts, links, Python tests and Solidity projects offline."
	@echo "             CI uses Python 3.12 and Forge with each lesson's solc already installed."

check:
	@tools/check.sh

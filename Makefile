CXX ?= c++
CXXFLAGS ?= -O3 -std=c++17 -Wall -Wextra -Wpedantic
PYTHON ?= python3

.PHONY: verify timing session-timing sanitize
build/retrieve: src/main.cpp src/engine.hpp
	@mkdir -p build
	$(CXX) $(CXXFLAGS) src/main.cpp -o $@

build/test-engine: tests/test_engine.cpp src/engine.hpp
	@mkdir -p build
	$(CXX) $(CXXFLAGS) -Isrc tests/test_engine.cpp -o $@

build/timing: src/timing.cpp src/engine.hpp
	@mkdir -p build
	$(CXX) $(CXXFLAGS) src/timing.cpp -o $@

verify: build/retrieve build/test-engine
	./build/test-engine
	$(PYTHON) -m unittest discover -s tests
	$(PYTHON) tools/prepare.py
	$(PYTHON) tools/audit.py --engine build/retrieve
	$(PYTHON) tools/site_data.py --check
	$(PYTHON) -m tools.round_analysis
	$(PYTHON) -m tools.round_reference

timing: build/timing
	$(PYTHON) tools/latency.py --compiler "$(CXX)"

session-timing: build/retrieve
	$(PYTHON) tools/session_timing.py

sanitize: tests/test_engine.cpp src/engine.hpp
	@mkdir -p build
	$(CXX) -std=c++17 -O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer -Isrc tests/test_engine.cpp -o build/test-sanitized
	./build/test-sanitized

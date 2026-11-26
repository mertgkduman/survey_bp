"""Add a timer around the unmodified author construction for a benchmark build."""
import argparse
from pathlib import Path

INSERTION = """
    if (const char *repeat = std::getenv("NBDEM_MEASURE_REPEATS")) {
        out << '[';
        for (int i = 0, n = std::stoi(repeat); i < n; ++i) {
            auto start = std::chrono::steady_clock::now();
            auto candidate = circuit_to_nonbinary_dem(circuit, options);
            auto elapsed = std::chrono::steady_clock::now() - start;
            if (candidate.columns.size() != model.columns.size()) throw std::runtime_error("unstable model size");
            if (i) out << ',';
            out << std::chrono::duration_cast<std::chrono::nanoseconds>(elapsed).count();
        }
        out << "]\\n";
        return EXIT_SUCCESS;
    }
"""

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("author_stim_checkout", type=Path)
    args = p.parse_args()
    source = args.author_stim_checkout / "src/stim/cmd/command_analyze_errors_nb.cc"
    text = source.read_text()
    include = '#include "stim/cmd/command_help.h"'
    anchor = "    auto model = circuit_to_nonbinary_dem(circuit, options);"
    if text.count(include) != 1 or text.count(anchor) != 1 or "NBDEM_MEASURE_REPEATS" in text:
        raise ValueError("instrumentation needs the pinned, uninstrumented author export")
    text = text.replace(include, "#include <chrono>\n#include <cstdlib>\n\n" + include)
    source.write_text(text.replace(anchor, anchor + INSERTION))

// Circuit signatures and split-merge-regroup for the supported Stim operations.
#include <algorithm>
#include <bit>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

using Signature = std::vector<uint64_t>;

static void xor_into(Signature &left, const Signature &right) {
    for (size_t i = 0; i < left.size(); ++i) left[i] ^= right[i];
}

static int first_bit(const Signature &value) {
    for (size_t i = 0; i < value.size(); ++i)
        if (value[i]) return static_cast<int>(64 * i + std::countr_zero(value[i]));
    return -1;
}

static void flip(Signature &value, size_t bit) {
    value[bit / 64] ^= uint64_t{1} << (bit % 64);
}

struct SignatureHash {
    size_t operator()(const Signature &value) const {
        uint64_t hash = 0x9e3779b97f4a7c15ULL;
        for (auto word : value) hash = std::rotl(hash ^ word, 19) * 0xbf58476d1ce4e5b9ULL;
        return hash;
    }
};

struct Basis {
    std::vector<int> pivots;
    std::vector<Signature> vectors;
    std::vector<unsigned> coordinates;

    unsigned reduce(Signature &value) const {
        unsigned coefficients = 0;
        for (size_t i = 0; i < pivots.size(); ++i) {
            const auto bit = pivots[i];
            if ((value[bit / 64] >> (bit % 64)) & 1U) {
                xor_into(value, vectors[i]);
                coefficients ^= coordinates[i];
            }
        }
        return coefficients;
    }

    bool insert(Signature vector) {
        const unsigned coordinate = reduce(vector);
        const int pivot = first_bit(vector);
        if (pivot < 0) return false;
        coordinates.push_back(coordinate ^ (1U << vectors.size()));
        pivots.push_back(pivot);
        vectors.push_back(std::move(vector));
        return true;
    }

    bool contains(Signature vector) const {
        reduce(vector);
        return first_bit(vector) < 0;
    }
};

static std::vector<Signature> reduced_rows(std::vector<Signature> rows) {
    if (rows.empty()) return rows;
    size_t next = 0;
    for (size_t bit = 0; bit < rows.front().size() * 64 && next < rows.size(); ++bit) {
        auto set = [bit](const Signature &x) { return (x[bit / 64] >> (bit % 64)) & 1U; };
        auto pivot = std::find_if(rows.begin() + next, rows.end(), set);
        if (pivot == rows.end()) continue;
        std::swap(rows[next], *pivot);
        for (size_t i = 0; i < rows.size(); ++i)
            if (i != next && set(rows[i])) xor_into(rows[i], rows[next]);
        ++next;
    }
    return rows;
}

struct Operation {
    std::string name;
    std::vector<int> targets;
    double arg = 0;
    int first_measurement = 0;
};

static Operation parse_instruction(const std::string &line) {
    Operation op;
    auto end = line.find_first_of(" (\t");
    op.name = line.substr(0, end);
    if (end != std::string::npos && line[end] == '(') {
        const auto close = line.find(')', end);
        if (close == std::string::npos) throw std::invalid_argument("missing closing parenthesis");
        op.arg = std::stod(line.substr(end + 1, close - end - 1));
        end = close + 1;
    }
    if (end == std::string::npos) return op;
    std::istringstream tokens(line.substr(end));
    std::string token;
    while (tokens >> token) {
        if (token.starts_with("rec[") && token.ends_with("]")) {
            op.targets.push_back(std::stoi(token.substr(4, token.size() - 5)));
        } else {
            size_t consumed = 0;
            const int value = std::stoi(token, &consumed);
            if (consumed != token.size() || value < 0) throw std::invalid_argument("unsupported target " + token);
            op.targets.push_back(value);
        }
    }
    return op;
}

static std::vector<Operation> parse(std::istream &input, bool nested = false) {
    std::string line;
    std::vector<Operation> operations;
    while (std::getline(input, line)) {
        if (const auto comment = line.find('#'); comment != std::string::npos) line.resize(comment);
        const auto start = line.find_first_not_of(" \t\r");
        if (start == std::string::npos) continue;
        line.erase(0, start);
        if (line[0] == '}') {
            if (!nested) throw std::invalid_argument("unexpected repeat terminator");
            return operations;
        }
        if (line.starts_with("REPEAT ")) {
            std::istringstream header(line);
            std::string repeat, brace;
            size_t count;
            if (!(header >> repeat >> count >> brace) || brace != "{") throw std::invalid_argument("invalid repeat header");
            const auto body = parse(input, true);
            operations.reserve(operations.size() + count * body.size());
            for (size_t i = 0; i < count; ++i) operations.insert(operations.end(), body.begin(), body.end());
        } else {
            operations.push_back(parse_instruction(line));
        }
    }
    if (nested) throw std::invalid_argument("unterminated repeat block");
    return operations;
}

static bool is_measurement(const std::string &name) {
    return name == "M" || name == "MX" || name == "MY" ||
           name == "MR" || name == "MRX" || name == "MRY";
}

struct Part {
    double probability = 0;
    size_t owner = 0;
    unsigned owner_rank = 0;
};

struct Column {
    std::vector<Signature> basis;
    std::vector<double> probabilities;
};

struct Model {
    int detectors = 0;
    int observables = 0;
    std::vector<Column> columns;
};

static Model make_model(std::vector<Operation> ops) {
    Model model;
    int measurements = 0, qubits = 0;
    for (auto &op : ops) {
        op.first_measurement = measurements;
        if (op.name == "DETECTOR") {
            ++model.detectors;
        } else if (op.name == "OBSERVABLE_INCLUDE") {
            model.observables = std::max(model.observables, static_cast<int>(op.arg) + 1);
        } else if (op.name != "QUBIT_COORDS" && op.name != "SHIFT_COORDS" && op.name != "TICK") {
            if (is_measurement(op.name)) measurements += op.targets.size();
            for (int q : op.targets) {
                if (q < 0) throw std::invalid_argument("unsupported feedback target");
                qubits = std::max(qubits, q + 1);
            }
        }
    }
    const Signature zero((model.detectors + model.observables + 63) / 64);
    std::vector<Signature> records(measurements, zero);
    int detector = 0;
    for (const auto &op : ops) {
        if (op.name != "DETECTOR" && op.name != "OBSERVABLE_INCLUDE") continue;
        const int bit = op.name == "DETECTOR" ? detector++ : model.detectors + static_cast<int>(op.arg);
        for (int target : op.targets) {
            if (target >= 0 || op.first_measurement + target < 0)
                throw std::invalid_argument("detector and observable targets must refer to past measurements");
            flip(records[op.first_measurement + target], bit);
        }
    }

    std::vector<Signature> x(qubits, zero), z(qubits, zero);
    std::unordered_map<Signature, Part, SignatureHash> merged;
    merged.reserve(ops.size() * 5);
    std::unordered_map<size_t, std::vector<Signature>> site_axes;
    site_axes.reserve(ops.size());
    auto add_site = [&](const std::vector<Signature> &axes, double source_p, size_t owner) {
        if (source_p == 0) return;
        if (!(source_p > 0 && source_p < 1.0)) throw std::invalid_argument("invalid noise probability");
        Basis span;
        for (const auto &axis : axes) span.insert(axis);
        if (span.vectors.empty()) return;
        site_axes.emplace(owner, axes);
        const unsigned states = 1U << axes.size();
        const double q = states == 2 ? source_p :
            -0.5 * std::expm1(std::log1p(-source_p * states / (states - 1)) / (states / 2));
        if (!(q > 0 && q < 1)) throw std::invalid_argument("depolarizing strength outside the factorized domain");
        Signature symptom = zero;
        for (unsigned mask = 1; mask < states; ++mask) {
            xor_into(symptom, axes[std::countr_zero(mask)]);
            if (first_bit(symptom) < 0) continue;
            auto &part = merged[symptom];
            part.probability += q - 2 * q * part.probability;
            if (span.vectors.size() > part.owner_rank ||
                (span.vectors.size() == part.owner_rank && owner < part.owner)) {
                part.owner = owner;
                part.owner_rank = span.vectors.size();
            }
        }
    };

    for (size_t i = ops.size(); i-- > 0;) {
        const auto &op = ops[i];
        const auto &name = op.name;
        const auto &targets = op.targets;
        const size_t owner = i * (static_cast<size_t>(qubits) * 2 + 1);
        if (name == "TICK" || name == "QUBIT_COORDS" || name == "SHIFT_COORDS" ||
            name == "DETECTOR" || name == "OBSERVABLE_INCLUDE" || name == "I" ||
            name == "X" || name == "Y" || name == "Z") continue;
        if (name == "CX" || name == "CNOT" || name == "CZ" || name == "SWAP" || name == "DEPOLARIZE2") {
            if (targets.size() % 2) throw std::invalid_argument("two-qubit instruction requires target pairs");
            for (size_t j = targets.size(); j > 0; j -= 2) {
                const int a = targets[j - 2], b = targets[j - 1];
                if (name == "CX" || name == "CNOT") {
                    xor_into(x[a], x[b]);
                    xor_into(z[b], z[a]);
                } else if (name == "CZ") {
                    xor_into(x[a], z[b]);
                    xor_into(x[b], z[a]);
                } else if (name == "SWAP") {
                    x[a].swap(x[b]);
                    z[a].swap(z[b]);
                } else {
                    add_site({x[a], z[a], x[b], z[b]}, op.arg, owner + j - 2);
                }
            }
            continue;
        }
        for (size_t j = targets.size(); j-- > 0;) {
            const int q = targets[j];
            if (name == "H") {
                x[q].swap(z[q]);
            } else if (name == "S" || name == "S_DAG") {
                xor_into(x[q], z[q]);
            } else if (name == "SQRT_X" || name == "SQRT_X_DAG") {
                xor_into(z[q], x[q]);
            } else if (name == "R" || name == "RX" || name == "RY") {
                x[q] = zero;
                z[q] = zero;
            } else if (is_measurement(name)) {
                const auto &symptom = records[op.first_measurement + j];
                if (op.arg) add_site({symptom}, op.arg, owner + j);
                if (name.starts_with("MR")) {
                    x[q] = zero;
                    z[q] = zero;
                }
                if (!name.ends_with("X")) xor_into(x[q], symptom);
                if (name.ends_with("X") || name.ends_with("Y")) xor_into(z[q], symptom);
            } else if (name == "DEPOLARIZE1") {
                add_site({x[q], z[q]}, op.arg, owner + j);
            } else if (name == "X_ERROR") {
                add_site({x[q]}, op.arg, owner + j);
            } else if (name == "Z_ERROR") {
                add_site({z[q]}, op.arg, owner + j);
            } else if (name == "Y_ERROR") {
                auto symptom = x[q];
                xor_into(symptom, z[q]);
                add_site({symptom}, op.arg, owner + j);
            } else {
                throw std::invalid_argument("unsupported instruction " + name);
            }
        }
    }

    std::map<size_t, std::vector<std::pair<const Signature *, double>>> grouped;
    for (const auto &[symptom, part] : merged) grouped[part.owner].push_back({&symptom, part.probability});
    for (auto &[owner, parts] : grouped) {
        std::ranges::sort(parts, [](const auto &a, const auto &b) { return *a.first < *b.first; });
        Basis span, basis;
        for (const auto &[symptom, _] : parts) span.insert(*symptom);
        std::vector<Signature> axes;
        for (const auto &native : site_axes.at(owner)) {
            if (span.contains(native) && basis.insert(native)) axes.push_back(native);
        }
        if (axes.size() != span.vectors.size()) {
            for (const auto &axis : reduced_rows(span.vectors))
                if (basis.insert(axis)) axes.push_back(axis);
        }
        std::vector<double> mass(1U << axes.size(), 0.0);
        mass[0] = 1.0;
        for (const auto &[symptom, q] : parts) {
            Signature vector = *symptom;
            const unsigned a = basis.reduce(vector);
            for (unsigned u = 0; u < mass.size(); ++u) {
                const unsigned v = u ^ a;
                if (u >= v) continue;
                const double left = mass[u], right = mass[v];
                mass[u] = (1 - q) * left + q * right;
                mass[v] = (1 - q) * right + q * left;
            }
        }
        model.columns.push_back({std::move(axes), std::move(mass)});
    }
    return model;
}

static void write_model(const Model &model) {
    std::cout << std::setprecision(17) << "{\"detector_count\":" << model.detectors
              << ",\"observable_count\":" << model.observables << ",\"columns\":[";
    bool comma = false;
    for (const auto &column : model.columns) {
        if (comma) std::cout << ',';
        comma = true;
        std::cout << "{\"basis\":[";
        for (size_t i = 0; i < column.basis.size(); ++i) {
            if (i) std::cout << ',';
            std::cout << '[';
            bool bit_comma = false;
            for (size_t w = 0; w < column.basis[i].size(); ++w) {
                for (auto word = column.basis[i][w]; word; word &= word - 1) {
                    if (bit_comma) std::cout << ',';
                    bit_comma = true;
                    std::cout << w * 64 + std::countr_zero(word);
                }
            }
            std::cout << ']';
        }
        std::cout << "],\"probabilities\":[";
        for (size_t u = 0; u < column.probabilities.size(); ++u) {
            if (u) std::cout << ',';
            std::cout << column.probabilities[u];
        }
        std::cout << "]}";
    }
    std::cout << "]}\n";
}

int main(int argc, char **argv) {
    std::ios::sync_with_stdio(false);
    try {
        if (argc != 2 && (argc != 4 || std::string(argv[2]) != "--measure"))
            throw std::invalid_argument("usage: nonbinary-dem CIRCUIT.stim [--measure REPEATS]");
        std::ifstream input(argv[1]);
        if (!input) throw std::invalid_argument("cannot open circuit");
        auto operations = parse(input);
        if (argc == 2) {
            write_model(make_model(std::move(operations)));
        } else {
            const int repeats = std::stoi(argv[3]);
            if (repeats < 1) throw std::invalid_argument("measurement needs a positive repeat count");
            auto warm = make_model(operations);
            std::cout << '[';
            for (int i = 0; i < repeats; ++i) {
                auto start = std::chrono::steady_clock::now();
                auto model = make_model(operations);
                auto elapsed = std::chrono::steady_clock::now() - start;
                if (model.columns.size() != warm.columns.size()) throw std::runtime_error("unstable model size");
                if (i) std::cout << ',';
                std::cout << std::chrono::duration_cast<std::chrono::nanoseconds>(elapsed).count();
            }
            std::cout << "]\n";
        }
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

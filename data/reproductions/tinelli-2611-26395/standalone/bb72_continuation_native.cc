#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <limits>
#include <unordered_map>
#include <vector>

#ifndef BB72_CERTIFICATE_MAX_COST_FACTOR
#define BB72_CERTIFICATE_MAX_COST_FACTOR 7.
#endif
#ifndef CERTIFICATE_DETECTORS
#define CERTIFICATE_DETECTORS 432
#endif

namespace {
constexpr int detectors = CERTIFICATE_DETECTORS;
constexpr int detector_words = (detectors + 63) / 64;
using Word = std::array<uint64_t, detector_words>;
constexpr double maximum_cost_factor = BB72_CERTIFICATE_MAX_COST_FACTOR;
static_assert(maximum_cost_factor > 0. && maximum_cost_factor <= 32.);
constexpr int owner_capacity = static_cast<int>(maximum_cost_factor) + 2;

struct Hash {
    size_t operator()(const Word& a) const {
        uint64_t h = 0x9e3779b97f4a7c15ULL;
        for (auto w : a) h = (h ^ w) * 0xbf58476d1ce4e5b9ULL;
        return h;
    }
};
struct State { Word word; double cost; uint16_t obs; int32_t owner; };
struct Pairs { double cost; int32_t a, b; };

bool empty(const Word& a) {
    uint64_t bits=0;
    for (auto w : a) bits|=w;
    return bits==0;
}
Word xor_word(const Word& a, const Word& b) {
    Word c;
    for (int i=0; i<detector_words; ++i) c[i]=a[i]^b[i];
    return c;
}
template <class F>
void each_bit(const Word& word,F fn) {
    for (int j=0; j<detector_words; ++j) {
        uint64_t x=word[j];
        while (x) {
            const int off=__builtin_ctzll(x);
            fn(j*64+off);
            x&=x-1;
        }
    }
}

struct Model {
    std::vector<State> states;
    std::unordered_map<Word,std::vector<int>,Hash> by_word;
    std::array<std::vector<int>,detectors> incidence;
    std::array<Word,detectors> overlaps{};
    std::vector<Pairs> null_pairs;
    double min_cost;

    Model(int count,const uint64_t* words,const double* weights,const uint16_t* obs,const int32_t* owner) {
        for (int i=0;i<count;++i) {
            State s{};
            std::copy_n(words+detector_words*i,detector_words,s.word.begin());
            s.cost=weights[i]; s.obs=obs[i]; s.owner=owner[i];
            states.push_back(s);
        }
        std::stable_sort(states.begin(),states.end(),[](const State& a,const State& b){return a.cost<b.cost;});
        min_cost=states.front().cost;
        for (int i=0;i<count;++i) {
            const State& s=states[i];
            auto& word=by_word[s.word];
            for (int j : word) {
                const State& previous=states[j];
                if (previous.obs!=s.obs && previous.owner!=s.owner)
                    null_pairs.push_back({previous.cost+s.cost,previous.owner,s.owner});
            }
            word.push_back(i);
            each_bit(s.word,[&](int bit) {
                incidence[bit].push_back(i);
                for (int j=0;j<detector_words;++j) overlaps[bit][j]|=s.word[j];
            });
        }
        std::stable_sort(null_pairs.begin(),null_pairs.end(),[](const Pairs& a,const Pairs& b){return a.cost<b.cost;});
    }
    bool seen(const int32_t* owners,int used,int32_t owner) const {
        for (int i=0;i<used;++i) if (owners[i]==owner) return true;
        return false;
    }

    double lower_bound(Word possible) const {
        double bound=0.;
        while (!empty(possible)) {
            int best=-1;
            size_t degree=std::numeric_limits<size_t>::max();
            each_bit(possible,[&](int bit) {
                if (incidence[bit].size()<degree) {best=bit;degree=incidence[bit].size();}
            });
            if (!degree) return std::numeric_limits<double>::infinity();
            bound+=states[incidence[best].front()].cost;
            for (int i=0;i<detector_words;++i) possible[i]&=~overlaps[best][i];
        }
        return bound;
    }

    bool rival(const Word& target,uint16_t logical,double budget,int32_t* owners,int used,int& visits,int limit) const {
        if (++visits>limit) return true;
        const bool zero=empty(target);
        if (zero && logical) return true;
        if (budget<min_cost) return false;
        const auto found=by_word.find(target);
        if (found!=by_word.end()) {
            for (int i : found->second) {
                const State& s=states[i];
                if (s.cost>budget) break;
                if (s.obs!=logical && !seen(owners,used,s.owner)) return true;
            }
        }
        if (budget<min_cost*2.) return false;
        if (zero && budget<min_cost*3.) {
            for (const Pairs& pair : null_pairs) {
                if (pair.cost>budget) return false;
                if (!seen(owners,used,pair.a) && !seen(owners,used,pair.b)) return true;
            }
            return false;
        }
        if (!zero && lower_bound(target)>budget+1e-10) return false;
        auto try_state=[&](const State& s) {
            if (seen(owners,used,s.owner)) return false;
            owners[used]=s.owner;
            return rival(xor_word(target,s.word),logical^s.obs,budget-s.cost,owners,used+1,visits,limit);
        };
        if (zero) {
            for (const auto& s : states) {
                if (s.cost+min_cost>budget) return false;
                if (try_state(s)) return true;
            }
            return false;
        }
        const std::vector<int>* best=nullptr;
        each_bit(target,[&](int bit) {
            const auto& list=incidence[bit];
            if (!best || list.size()<best->size()) best=&list;
        });
        for (int i : *best) {
            const State& s=states[i];
            if (s.cost+min_cost>budget) return false;
            if (try_state(s)) return true;
        }
        return false;
    }
};
}

extern "C" void* make_model(int n,const uint64_t* words,const double* cost,const uint16_t* obs,const int32_t* owner) {
    return new Model(n,words,cost,obs,owner);
}
extern "C" void destroy_model(void* p) {delete static_cast<Model*>(p);}
extern "C" int certificate_detector_count() {return detectors;}
extern "C" double certificate_cost_limit() {return maximum_cost_factor;}
extern "C" bool same_logical(void* p,const uint64_t* words,uint16_t obs,double budget,int limit) {
    const Model& m=*static_cast<Model*>(p);
    if (!std::isfinite(budget) || m.min_cost<=0. || budget>m.min_cost*maximum_cost_factor) return false;
    int32_t owners[owner_capacity]{};
    int visits=0;
    Word target;
    std::copy_n(words,detector_words,target.begin());
    return !m.rival(target,obs,budget,owners,0,visits,limit);
}

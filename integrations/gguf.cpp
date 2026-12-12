// Minimal local inference worker. No sockets, templates, file tools, or callbacks.
// Request: <byte count> <generation limit>\n<prompt bytes>
// Reply: <prompt tokens> <sampled tokens> <byte count>\n<answer bytes>
#include <llama.h>
#include <algorithm>
#include <cstdlib>
#include <iostream>
#include <string>
#include <vector>

static void log_errors(ggml_log_level level, const char *s, void *) {
    if (level == GGML_LOG_LEVEL_ERROR) std::cerr << s;
}

int main(int argc, char **argv) {
    const bool prefix_cache = argc == 6 && std::string(argv[5]) == "system-cache";
    if (argc != 5 && !prefix_cache) return 2;
    const int capacity = std::atoi(argv[2]), threads = std::atoi(argv[3]);
    if (capacity < 64 || capacity > 131072 || threads < 1 || threads > 64) return 2;
    llama_log_set(log_errors, nullptr);
    llama_backend_init();
    auto model_params = llama_model_default_params();
    model_params.n_gpu_layers = std::atoi(argv[4]);
    // A zero layer count alone still initializes every visible accelerator.
    ggml_backend_dev_t cpu_only[] = {nullptr};
    if (model_params.n_gpu_layers == 0) model_params.devices = cpu_only;
    auto *model = llama_model_load_from_file(argv[1], model_params);
    if (!model) return 3;
    const auto *vocab = llama_model_get_vocab(model);
    auto params = llama_context_default_params();
    params.n_ctx = capacity;
    if (model_params.n_gpu_layers == 0) {
        params.offload_kqv = false;
        params.op_offload = false;
    }
    params.n_threads = params.n_threads_batch = threads;
    params.n_batch = std::min(capacity, 512);
    auto *ctx = llama_init_from_model(model, params);
    if (!ctx) return 4;
    auto *batch = llama_batch_ext_init(ctx);
    auto *sampler = llama_sampler_init_greedy();
    if (!batch || !sampler) return 5;
    std::cout << "READY\n" << std::flush;
    std::vector<llama_token> prior;
    int length, limit;
    while (std::cin >> length >> limit) {
        if (length < 1 || length > 1048576 || limit < 1 || limit > capacity ||
            std::cin.get() != '\n') return 6;
        std::string prompt(length, '\0');
        if (!std::cin.read(prompt.data(), length)) return 7;
        std::vector<llama_token> tokens(capacity);
        const int count = llama_tokenize(vocab, prompt.data(), length, tokens.data(),
                                         capacity, true, true);
        if (count <= 0 || count > capacity - limit) {
            std::cout << "OVERFLOW\n" << std::flush;
            continue;
        }
        // Optional for long, repeated system instructions. Never reuse user or
        // answer positions. Split the first batch at the same boundary even
        // on a cache miss so resumed and uninterrupted prefill are identical.
        int at = 0, generated = 0, split = 0;
        if (prefix_cache && prompt.rfind("<|im_start|>system\n", 0) == 0) {
            const std::string terminator = "<|im_end|>";
            auto pos = prompt.find(terminator);
            if (pos == std::string::npos) return 12;
            std::vector<llama_token> system(capacity);
            split = llama_tokenize(vocab, prompt.data(), pos + terminator.size(),
                                   system.data(), capacity, true, true);
            if (split <= 0 || split >= count) return 12;
            system.resize(split);
            if (!std::equal(system.begin(), system.end(), tokens.begin())) return 12;
            if (prior == system && llama_memory_seq_rm(llama_get_memory(ctx), 0, split, -1))
                at = split;
            prior.swap(system);
        } else {
            prior.clear();
        }
        if (!at) llama_memory_clear(llama_get_memory(ctx), true);
        llama_sampler_reset(sampler);
        std::string answer;
        while (generated < limit) {
            const int end = std::min(at < split ? split : count + generated, at + int(params.n_batch));
            llama_batch_ext_clear(batch);
            while (at < end) {
                const int i = llama_batch_ext_add_token(batch, 0, tokens[at]);
                const llama_pos pos = at++;
                if (i < 0 || !llama_batch_ext_set_pos(batch, i, &pos)) return 8;
                if (at == end && !llama_batch_ext_set_output_logits(batch, i, true)) return 9;
            }
            if (llama_process(ctx, LLAMA_PROCESS_TYPE_DECODE, batch)) return 10;
            if (at < count) continue;
            auto id = llama_sampler_sample(sampler, ctx, -1);
            tokens[count + generated++] = id;
            if (llama_vocab_is_eog(vocab, id)) break;
            char piece[4096];
            int n = llama_token_to_piece(vocab, id, piece, sizeof(piece), 0, false);
            if (n < 0) return 11;
            answer.append(piece, n);
        }
        std::cout << count << ' ' << generated << ' ' << answer.size() << '\n'
                  << answer << std::flush;
    }
    llama_sampler_free(sampler);
    llama_batch_ext_free(batch);
    llama_free(ctx);
    llama_model_free(model);
    llama_backend_free();
}

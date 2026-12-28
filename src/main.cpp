#include "gcrt/frontend.hpp"
int main(int argc, char** argv) {
    gcrt::GameInfo game{};
    game.title = "Resident Evil Zero - Pocket Native GC";
    game.efb_height = 480;
    return gcrt::run_frontend(game, argc, argv);
}

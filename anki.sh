#!/bin/bash

# Anki Helper Menu
# Simple interactive menu for running Anki scripts

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

# Colors for pretty output
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

show_menu() {
    clear
    echo -e "${BLUE}╔════════════════════════════════════════╗${NC}"
    echo -e "${BLUE}║${NC}        ${GREEN}Anki Card Enhancer${NC}         ${BLUE}║${NC}"
    echo -e "${BLUE}╚════════════════════════════════════════╝${NC}"
    echo ""
    echo "  1) Add etymology (word breakdowns)"
    echo "  2) Add images"
    echo "  3) Add both (parallel)"
    echo ""
    echo -e "  ${YELLOW}Dry Run Mode (preview only):${NC}"
    echo "  4) Preview etymology"
    echo "  5) Preview images"
    echo ""
    echo -e "  ${YELLOW}Force Update:${NC}"
    echo "  6) Re-analyze etymology (all cards)"
    echo "  7) Replace images (all cards)"
    echo ""
    echo "  0) Exit"
    echo ""
    echo -n "Choose an option: "
}

run_etymology() {
    local dry_run=$1
    local force=$2

    echo -e "\n${GREEN}Running etymology adder...${NC}\n"

    cmd="python3 anki_etymology_adder.py"
    [[ "$dry_run" == "true" ]] && cmd="$cmd --dry-run"
    [[ "$force" == "true" ]] && cmd="$cmd --force"

    eval $cmd

    echo -e "\n${GREEN}Done!${NC}"
    read -p "Press Enter to continue..."
}

run_images() {
    local dry_run=$1

    echo -e "\n${GREEN}Running image adder...${NC}\n"

    cmd="python3 anki_image_adder.py"
    [[ "$dry_run" == "true" ]] && cmd="$cmd --dry-run"

    eval $cmd

    echo -e "\n${GREEN}Done!${NC}"
    read -p "Press Enter to continue..."
}

run_both_parallel() {
    echo -e "\n${GREEN}Running both scripts in parallel...${NC}"
    echo -e "${YELLOW}Etymology and images will run simultaneously.${NC}\n"

    python3 anki_etymology_adder.py &
    PID1=$!

    python3 anki_image_adder.py &
    PID2=$!

    echo "Etymology: PID $PID1"
    echo "Images:    PID $PID2"
    echo ""
    echo "Waiting for both to complete..."

    wait $PID1
    wait $PID2

    echo -e "\n${GREEN}Both scripts completed!${NC}"
    read -p "Press Enter to continue..."
}

# Main loop
while true; do
    show_menu
    read -r choice

    case $choice in
        1)
            run_etymology "false" "false"
            ;;
        2)
            run_images "false"
            ;;
        3)
            run_both_parallel
            ;;
        4)
            run_etymology "true" "false"
            ;;
        5)
            run_images "true"
            ;;
        6)
            echo ""
            read -p "This will re-analyze ALL cards. Continue? (y/n) " -n 1 -r
            echo
            if [[ $REPLY =~ ^[Yy]$ ]]; then
                run_etymology "false" "true"
            fi
            ;;
        7)
            echo ""
            read -p "This will replace ALL images. Continue? (y/n) " -n 1 -r
            echo
            if [[ $REPLY =~ ^[Yy]$ ]]; then
                echo -e "\n${YELLOW}Note: Image replacement not yet implemented in image script.${NC}"
                read -p "Press Enter to continue..."
            fi
            ;;
        0)
            echo -e "\n${GREEN}Goodbye!${NC}\n"
            exit 0
            ;;
        *)
            echo -e "\n${YELLOW}Invalid option. Please try again.${NC}"
            sleep 2
            ;;
    esac
done

import sys


def main():
    while True:
        sys.stdout.write("$ ")
        sys.stdout.flush()
        
        command = sys.stdin.readline().strip()
        
        if command == "exit":
            sys.exit(0)
        elif command:
            sys.stdout.write(f"{command}: command not found\n")


if __name__ == "__main__":
    main()

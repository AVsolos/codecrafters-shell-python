import sys


def main():
    while True:
        sys.stdout.write("$ ")
        sys.stdout.flush()
        
        command_line = sys.stdin.readline().strip()
        
        if not command_line:
            continue
        
        parts = command_line.split()
        command = parts[0]
        args = parts[1:]
        
        if command == "exit":
            sys.exit(0)
        elif command == "echo":
            sys.stdout.write(" ".join(args) + "\n")
        else:
            sys.stdout.write(f"{command}: command not found\n")


if __name__ == "__main__":
    main()

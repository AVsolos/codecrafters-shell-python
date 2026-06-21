import sys
import os


BUILTINS = {"exit", "echo", "type"}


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
        elif command == "type":
            if args:
                target = args[0]
                if target in BUILTINS:
                    sys.stdout.write(f"{target} is a shell builtin\n")
                else:
                    # Search in PATH
                    path_env = os.environ.get("PATH", "")
                    path_dirs = path_env.split(":")
                    found = False
                    for directory in path_dirs:
                        if not directory:
                            continue
                        full_path = os.path.join(directory, target)
                        if os.path.isfile(full_path) and os.access(full_path, os.X_OK):
                            sys.stdout.write(f"{target} is {full_path}\n")
                            found = True
                            break
                    if not found:
                        sys.stdout.write(f"{target}: not found\n")
        else:
            sys.stdout.write(f"{command}: command not found\n")


if __name__ == "__main__":
    main()

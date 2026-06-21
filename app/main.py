import sys
import os
import subprocess


BUILTINS = {"exit", "echo", "type"}


def find_executable_in_path(command):
    """Search for an executable in PATH. Returns full path if found, None otherwise."""
    path_env = os.environ.get("PATH", "")
    path_dirs = path_env.split(":")
    for directory in path_dirs:
        if not directory:
            continue
        full_path = os.path.join(directory, command)
        if os.path.isfile(full_path) and os.access(full_path, os.X_OK):
            return full_path
    return None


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
                    full_path = find_executable_in_path(target)
                    if full_path:
                        sys.stdout.write(f"{target} is {full_path}\n")
                    else:
                        sys.stdout.write(f"{target}: not found\n")
        else:
            # Try to execute as external program
            full_path = find_executable_in_path(command)
            if full_path:
                try:
                    subprocess.run([full_path] + args)
                except Exception as e:
                    sys.stdout.write(f"Error executing {command}: {e}\n")
            else:
                sys.stdout.write(f"{command}: command not found\n")


if __name__ == "__main__":
    main()

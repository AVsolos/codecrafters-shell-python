import sys
import os
import subprocess
import shlex


BUILTINS = {"exit", "echo", "type", "pwd", "cd"}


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
        
        try:
            parts = shlex.split(command_line)
        except ValueError:
            # Handle unclosed quotes
            sys.stdout.write("syntax error: unclosed quote\n")
            continue
        
        if not parts:
            continue
        
        command = parts[0]
        args = parts[1:]
        
        if command == "exit":
            sys.exit(0)
        elif command == "echo":
            sys.stdout.write(" ".join(args) + "\n")
        elif command == "pwd":
            sys.stdout.write(os.getcwd() + "\n")
        elif command == "cd":
            if args:
                path = args[0]
                # Handle ~ (home directory)
                if path == "~":
                    path = os.environ.get("HOME", "/root")
                if os.path.isdir(path):
                    os.chdir(path)
                else:
                    sys.stdout.write(f"cd: {args[0]}: No such file or directory\n")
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
                    # Build command string with proper escaping
                    cmd_parts = [shlex.quote(command)] + [shlex.quote(arg) for arg in args]
                    cmd_str = " ".join(cmd_parts)
                    subprocess.run(cmd_str, shell=True)
                except Exception as e:
                    sys.stdout.write(f"Error executing {command}: {e}\n")
            else:
                sys.stdout.write(f"{command}: command not found\n")


if __name__ == "__main__":
    main()

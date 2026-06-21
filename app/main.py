import sys
import os
import subprocess
import shlex


BUILTINS = {"exit", "echo", "type", "pwd", "cd", "jobs"}

# Background job tracking
next_job_number = 1
background_jobs = {}  # Maps job_number -> (pid, command)
current_job = None  # Most recently started job
previous_job = None  # Second most recently started job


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
    global next_job_number, current_job, previous_job
    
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
        
        # Check for background job marker (&)
        is_background = False
        if parts and parts[-1] == '&':
            is_background = True
            parts = parts[:-1]
        
        if not parts:
            continue
        
        # Check for output redirection (>>, 1>>, >, or 1>)
        output_file = None
        append_output = False
        if '1>>' in parts:
            idx = parts.index('1>>')
            if idx + 1 < len(parts):
                output_file = parts[idx + 1]
                append_output = True
                parts = parts[:idx]
        elif '>>' in parts:
            idx = parts.index('>>')
            if idx + 1 < len(parts):
                output_file = parts[idx + 1]
                append_output = True
                parts = parts[:idx]
        elif '1>' in parts:
            idx = parts.index('1>')
            if idx + 1 < len(parts):
                output_file = parts[idx + 1]
                append_output = False
                parts = parts[:idx]
        elif '>' in parts:
            idx = parts.index('>')
            if idx + 1 < len(parts):
                output_file = parts[idx + 1]
                append_output = False
                parts = parts[:idx]
        
        # Check for error redirection (2>> or 2>)
        error_file = None
        append_error = False
        if '2>>' in parts:
            idx = parts.index('2>>')
            if idx + 1 < len(parts):
                error_file = parts[idx + 1]
                append_error = True
                parts = parts[:idx]
        elif '2>' in parts:
            idx = parts.index('2>')
            if idx + 1 < len(parts):
                error_file = parts[idx + 1]
                append_error = False
                parts = parts[:idx]
        
        command = parts[0]
        args = parts[1:]
        
        # Open output file if redirection is specified
        output_fp = None
        error_fp = None
        if output_file:
            try:
                mode = 'a' if append_output else 'w'
                output_fp = open(output_file, mode)
            except Exception as e:
                sys.stdout.write(f"Error opening file: {e}\n")
                continue
        if error_file:
            try:
                mode = 'a' if append_error else 'w'
                error_fp = open(error_file, mode)
            except Exception as e:
                sys.stdout.write(f"Error opening file: {e}\n")
                if output_fp:
                    output_fp.close()
                continue
        
        try:
            if command == "exit":
                sys.exit(0)
            elif command == "echo":
                output = " ".join(args) + "\n"
                if output_fp:
                    output_fp.write(output)
                else:
                    sys.stdout.write(output)
            elif command == "pwd":
                output = os.getcwd() + "\n"
                if output_fp:
                    output_fp.write(output)
                else:
                    sys.stdout.write(output)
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
                        output = f"{target} is a shell builtin\n"
                    else:
                        full_path = find_executable_in_path(target)
                        if full_path:
                            output = f"{target} is {full_path}\n"
                        else:
                            output = f"{target}: not found\n"
                    if output_fp:
                        output_fp.write(output)
                    else:
                        sys.stdout.write(output)
            elif command == "jobs":
                # List background jobs with proper markers
                # First, check for completed jobs and update their status
                jobs_to_remove = []
                for job_number in background_jobs.keys():
                    job_info = background_jobs[job_number]
                    process = job_info['process']
                    # poll() returns None if process is still running, otherwise returns exit code
                    if process.poll() is not None:
                        job_info['status'] = 'Done'
                
                # Display jobs and remove completed ones
                for job_number in sorted(background_jobs.keys()):
                    job_info = background_jobs[job_number]
                    pid = job_info['pid']
                    cmd = job_info['cmd']
                    status = job_info['status']
                    
                    # Mark Done jobs for removal
                    if status == 'Done':
                        jobs_to_remove.append(job_number)
                
                # Calculate markers based on current remaining jobs
                remaining_jobs = [jn for jn in sorted(background_jobs.keys()) if jn not in jobs_to_remove]
                current_marker_job = remaining_jobs[-1] if remaining_jobs else None
                previous_marker_job = remaining_jobs[-2] if len(remaining_jobs) >= 2 else None
                
                # Display all jobs
                for job_number in sorted(background_jobs.keys()):
                    job_info = background_jobs[job_number]
                    pid = job_info['pid']
                    cmd = job_info['cmd']
                    status = job_info['status']
                    
                    # Determine marker: + for current, - for previous, space for others
                    if job_number == current_marker_job:
                        marker = "+"
                    elif job_number == previous_marker_job:
                        marker = "-"
                    else:
                        marker = " "
                    
                    # Add trailing & for Running jobs, but not for Done jobs
                    if status == 'Running':
                        cmd_display = cmd + " &"
                    else:
                        cmd_display = cmd
                    
                    # Format: [1]+  Running                 sleep 10 &
                    # The status field is padded to 24 characters total
                    status_padded = status.ljust(24)
                    output = f"[{job_number}]{marker}  {status_padded}{cmd_display}\n"
                    if output_fp:
                        output_fp.write(output)
                    else:
                        sys.stdout.write(output)
                
                # Remove completed jobs
                for job_number in jobs_to_remove:
                    del background_jobs[job_number]
            else:
                # Try to execute as external program
                full_path = find_executable_in_path(command)
                if full_path:
                    try:
                        cmd_parts = [shlex.quote(command)] + [shlex.quote(arg) for arg in args]
                        cmd_str = " ".join(cmd_parts)
                        
                        if is_background:
                            # Run in background
                            process = subprocess.Popen(cmd_str, shell=True, stdout=output_fp, stderr=error_fp)
                            job_number = next_job_number
                            next_job_number += 1
                            # Store job information
                            background_jobs[job_number] = {
                                'pid': process.pid,
                                'cmd': cmd_str,
                                'process': process,
                                'status': 'Running'
                            }
                            # Update current and previous job tracking
                            previous_job = current_job
                            current_job = job_number
                            sys.stdout.write(f"[{job_number}] {process.pid}\n")
                        else:
                            # Run in foreground
                            subprocess.run(cmd_str, shell=True, stdout=output_fp, stderr=error_fp)
                    except Exception as e:
                        sys.stdout.write(f"Error executing {command}: {e}\n")
                else:
                    sys.stdout.write(f"{command}: command not found\n")
        finally:
            if output_fp:
                output_fp.close()
            if error_fp:
                error_fp.close()


if __name__ == "__main__":
    main()

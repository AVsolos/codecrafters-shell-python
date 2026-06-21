import sys
import os
import subprocess
import shlex
import io


BUILTINS = {"exit", "echo", "type", "pwd", "cd", "jobs"}

# Background job tracking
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


def execute_builtin_echo(args, output_stream=None):
    """Execute echo builtin with optional output stream."""
    output = " ".join(args) + "\n"
    if output_stream is None:
        sys.stdout.write(output)
    else:
        output_stream.write(output)


def execute_builtin_pwd(args, output_stream=None):
    """Execute pwd builtin with optional output stream."""
    output = os.getcwd() + "\n"
    if output_stream is None:
        sys.stdout.write(output)
    else:
        output_stream.write(output)


def execute_builtin_type(args, output_stream=None):
    """Execute type builtin with optional output stream."""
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
        if output_stream is None:
            sys.stdout.write(output)
        else:
            output_stream.write(output)


def reap_background_jobs():
    """Check for completed background jobs, display them as Done, and remove them."""
    global background_jobs
    
    # Check for completed jobs and update their status
    jobs_to_remove = []
    for job_number in background_jobs.keys():
        job_info = background_jobs[job_number]
        process = job_info['process']
        # poll() returns None if process is still running, otherwise returns exit code
        if process.poll() is not None and job_info['status'] == 'Running':
            job_info['status'] = 'Done'
    
    # Calculate markers based on ALL current jobs (including Done ones)
    all_job_numbers = sorted(background_jobs.keys())
    current_marker_job = all_job_numbers[-1] if all_job_numbers else None
    previous_marker_job = all_job_numbers[-2] if len(all_job_numbers) >= 2 else None
    
    # Display and remove Done jobs
    for job_number in sorted(background_jobs.keys()):
        job_info = background_jobs[job_number]
        status = job_info['status']
        
        if status == 'Done':
            pid = job_info['pid']
            cmd = job_info['cmd']
            
            # Determine marker: + for current, - for previous, space for others
            if job_number == current_marker_job:
                marker = "+"
            elif job_number == previous_marker_job:
                marker = "-"
            else:
                marker = " "
            
            # Format Done jobs without trailing &
            status_padded = status.ljust(24)
            output = f"[{job_number}]{marker}  {status_padded}{cmd}\n"
            sys.stdout.write(output)
            jobs_to_remove.append(job_number)
    
    # Remove completed jobs
    for job_number in jobs_to_remove:
        del background_jobs[job_number]


def main():
    global current_job, previous_job
    
    while True:
        # Reap completed background jobs before showing prompt
        reap_background_jobs()
        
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
        
        # Check for pipes (|)
        has_pipe = False
        pipe_index = -1
        if '|' in parts:
            has_pipe = True
            pipe_index = parts.index('|')
        
        # Handle pipeline
        if has_pipe:
            # Split into left and right commands
            left_parts = parts[:pipe_index]
            right_parts = parts[pipe_index + 1:]
            
            if not left_parts or not right_parts:
                sys.stdout.write("syntax error: pipe with missing command\n")
                continue
            
            left_cmd = left_parts[0]
            left_args = left_parts[1:]
            right_cmd = right_parts[0]
            right_args = right_parts[1:]
            
            # Check if commands are built-ins
            left_is_builtin = left_cmd in BUILTINS
            right_is_builtin = right_cmd in BUILTINS
            
            # Check for output redirection on right side
            output_file = None
            append_output = False
            error_file = None
            append_error = False
            
            # Extract redirections from right_parts
            if '1>>' in right_parts:
                idx = right_parts.index('1>>')
                if idx + 1 < len(right_parts):
                    output_file = right_parts[idx + 1]
                    append_output = True
                    right_args = right_parts[1:idx]
            elif '>>' in right_parts:
                idx = right_parts.index('>>')
                if idx + 1 < len(right_parts):
                    output_file = right_parts[idx + 1]
                    append_output = True
                    right_args = right_parts[1:idx]
            elif '1>' in right_parts:
                idx = right_parts.index('1>')
                if idx + 1 < len(right_parts):
                    output_file = right_parts[idx + 1]
                    append_output = False
                    right_args = right_parts[1:idx]
            elif '>' in right_parts:
                idx = right_parts.index('>')
                if idx + 1 < len(right_parts):
                    output_file = right_parts[idx + 1]
                    append_output = False
                    right_args = right_parts[1:idx]
            
            if '2>>' in right_parts:
                idx = right_parts.index('2>>')
                if idx + 1 < len(right_parts):
                    error_file = right_parts[idx + 1]
                    append_error = True
                    # Update right_args to exclude the redirection
                    right_args = [a for a in right_args if a not in ('2>>', error_file)]
            elif '2>' in right_parts:
                idx = right_parts.index('2>')
                if idx + 1 < len(right_parts):
                    error_file = right_parts[idx + 1]
                    append_error = False
                    right_args = [a for a in right_args if a not in ('2>', error_file)]
            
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
                # Case 1: Both are external commands
                if not left_is_builtin and not right_is_builtin:
                    left_cmd_parts = [shlex.quote(c) for c in left_parts]
                    left_cmd_str = " ".join(left_cmd_parts)
                    
                    right_cmd_parts = [shlex.quote(c) for c in right_parts]
                    right_cmd_str = " ".join(right_cmd_parts)
                    
                    left_proc = subprocess.Popen(left_cmd_str, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    right_proc = subprocess.Popen(right_cmd_str, shell=True, stdin=left_proc.stdout, stdout=output_fp, stderr=error_fp)
                    
                    left_proc.stdout.close()
                    right_proc.wait()
                    left_proc.wait()
                
                # Case 2: Left is built-in, right is external
                elif left_is_builtin and not right_is_builtin:
                    # Capture left built-in output
                    left_output = io.StringIO()
                    if left_cmd == "echo":
                        execute_builtin_echo(left_args, output_stream=left_output)
                    elif left_cmd == "pwd":
                        execute_builtin_pwd(left_args, output_stream=left_output)
                    elif left_cmd == "type":
                        execute_builtin_type(left_args, output_stream=left_output)
                    # For other built-ins that don't produce output in a pipeline
                    
                    left_output_str = left_output.getvalue()
                    
                    # Run right command with captured output as stdin
                    right_cmd_parts = [shlex.quote(c) for c in right_parts]
                    right_cmd_str = " ".join(right_cmd_parts)
                    
                    right_proc = subprocess.Popen(right_cmd_str, shell=True, stdin=subprocess.PIPE, stdout=output_fp, stderr=error_fp)
                    right_proc.stdin.write(left_output_str.encode())
                    right_proc.stdin.close()
                    right_proc.wait()
                
                # Case 3: Left is external, right is built-in
                elif not left_is_builtin and right_is_builtin:
                    # Run left command and capture output
                    left_cmd_parts = [shlex.quote(c) for c in left_parts]
                    left_cmd_str = " ".join(left_cmd_parts)
                    
                    left_proc = subprocess.Popen(left_cmd_str, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    left_output, _ = left_proc.communicate()
                    
                    # Run right built-in with output redirected
                    final_output = output_fp if output_fp else sys.stdout
                    if right_cmd == "echo":
                        execute_builtin_echo(right_args, output_stream=final_output)
                    elif right_cmd == "pwd":
                        execute_builtin_pwd(right_args, output_stream=final_output)
                    elif right_cmd == "type":
                        execute_builtin_type(right_args, output_stream=final_output)
                
                # Case 4: Both are built-ins
                else:
                    # Capture left built-in output
                    left_output = io.StringIO()
                    if left_cmd == "echo":
                        execute_builtin_echo(left_args, output_stream=left_output)
                    elif left_cmd == "pwd":
                        execute_builtin_pwd(left_args, output_stream=left_output)
                    elif left_cmd == "type":
                        execute_builtin_type(left_args, output_stream=left_output)
                    
                    # Run right built-in with output redirected
                    final_output = output_fp if output_fp else sys.stdout
                    if right_cmd == "echo":
                        execute_builtin_echo(right_args, output_stream=final_output)
                    elif right_cmd == "pwd":
                        execute_builtin_pwd(right_args, output_stream=final_output)
                    elif right_cmd == "type":
                        execute_builtin_type(right_args, output_stream=final_output)
                
            except Exception as e:
                sys.stdout.write(f"Error executing pipeline: {e}\n")
            finally:
                if output_fp:
                    output_fp.close()
                if error_fp:
                    error_fp.close()
            
            continue
        
        # Continue with existing single-command logic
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
                execute_builtin_echo(args, output_stream=output_fp if output_fp else sys.stdout)
            elif command == "pwd":
                execute_builtin_pwd(args, output_stream=output_fp if output_fp else sys.stdout)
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
                execute_builtin_type(args, output_stream=output_fp if output_fp else sys.stdout)
            elif command == "jobs":
                # Check for completed jobs and update their status
                for job_number in background_jobs.keys():
                    job_info = background_jobs[job_number]
                    process = job_info['process']
                    # poll() returns None if process is still running, otherwise returns exit code
                    if process.poll() is not None and job_info['status'] == 'Running':
                        job_info['status'] = 'Done'
                
                # Calculate markers based only on all jobs (including Done)
                all_job_numbers = sorted(background_jobs.keys())
                current_marker_job = all_job_numbers[-1] if all_job_numbers else None
                previous_marker_job = all_job_numbers[-2] if len(all_job_numbers) >= 2 else None
                
                # Display all jobs
                jobs_to_remove = []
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
                    
                    # Add trailing & for Running jobs only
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
                    
                    # Mark Done jobs for removal
                    if status == 'Done':
                        jobs_to_remove.append(job_number)
                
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
                            # Assign job number: 1 if table is empty, otherwise max+1
                            if background_jobs:
                                job_number = max(background_jobs.keys()) + 1
                            else:
                                job_number = 1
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

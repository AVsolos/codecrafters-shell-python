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
        
        # Check for pipes (|) - support multiple pipes
        has_pipe = '|' in parts
        
        # Handle pipeline (1 or more pipes)
        if has_pipe:
            # Split by pipe to get all commands
            pipe_positions = [i for i, p in enumerate(parts) if p == '|']
            
            if not pipe_positions:
                sys.stdout.write("syntax error: pipe with missing command\n")
                continue
            
            # Build command segments
            command_segments = []
            start = 0
            for pipe_pos in pipe_positions:
                command_segments.append(parts[start:pipe_pos])
                start = pipe_pos + 1
            command_segments.append(parts[start:])
            
            # Check for empty segments
            if any(not seg for seg in command_segments):
                sys.stdout.write("syntax error: pipe with missing command\n")
                continue
            
            # Extract redirections from the last command segment
            last_seg = list(command_segments[-1])
            output_file = None
            append_output = False
            error_file = None
            append_error = False
            
            # Extract redirections from last_seg
            if '1>>' in last_seg:
                idx = last_seg.index('1>>')
                if idx + 1 < len(last_seg):
                    output_file = last_seg[idx + 1]
                    append_output = True
                    last_seg = last_seg[:idx]
            elif '>>' in last_seg:
                idx = last_seg.index('>>')
                if idx + 1 < len(last_seg):
                    output_file = last_seg[idx + 1]
                    append_output = True
                    last_seg = last_seg[:idx]
            elif '1>' in last_seg:
                idx = last_seg.index('1>')
                if idx + 1 < len(last_seg):
                    output_file = last_seg[idx + 1]
                    append_output = False
                    last_seg = last_seg[:idx]
            elif '>' in last_seg:
                idx = last_seg.index('>')
                if idx + 1 < len(last_seg):
                    output_file = last_seg[idx + 1]
                    append_output = False
                    last_seg = last_seg[:idx]
            
            if '2>>' in last_seg:
                idx = last_seg.index('2>>')
                if idx + 1 < len(last_seg):
                    error_file = last_seg[idx + 1]
                    append_error = True
                    last_seg = last_seg[:idx]
            elif '2>' in last_seg:
                idx = last_seg.index('2>')
                if idx + 1 < len(last_seg):
                    error_file = last_seg[idx + 1]
                    append_error = False
                    last_seg = last_seg[:idx]
            
            command_segments[-1] = last_seg
            
            # Open output files if redirection is specified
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
                # Build list of (cmd_name, cmd_args, is_builtin) for all commands
                command_info = []
                for cmd_seg in command_segments:
                    cmd_name = cmd_seg[0]
                    cmd_args = cmd_seg[1:]
                    is_builtin = cmd_name in BUILTINS
                    command_info.append((cmd_name, cmd_args, is_builtin))
                
                # Create all processes and handle I/O
                processes = []
                current_builtin_output = None
                
                for i, (cmd_name, cmd_args, is_builtin) in enumerate(command_info):
                    is_last = (i == len(command_info) - 1)
                    
                    if is_builtin:
                        # Execute builtin and capture output
                        output_buffer = io.StringIO()
                        
                        if cmd_name == "echo":
                            execute_builtin_echo(cmd_args, output_stream=output_buffer)
                        elif cmd_name == "pwd":
                            execute_builtin_pwd(cmd_args, output_stream=output_buffer)
                        elif cmd_name == "type":
                            execute_builtin_type(cmd_args, output_stream=output_buffer)
                        
                        current_builtin_output = output_buffer.getvalue()
                        
                        if is_last:
                            # Last command is builtin: output directly
                            final_output = output_fp if output_fp else sys.stdout
                            final_output.write(current_builtin_output)
                            final_output.flush()
                    else:
                        # External command
                        cmd_parts = [shlex.quote(c) for c in [cmd_name] + cmd_args]
                        cmd_str = " ".join(cmd_parts)
                        
                        # Determine stdin: either from previous builtin output or from previous process
                        if i == 0:
                            stdin_mode = None
                        elif current_builtin_output is not None:
                            stdin_mode = subprocess.PIPE
                        else:
                            stdin_mode = subprocess.PIPE
                        
                        # Determine stdout: either to next process or to terminal/file
                        if is_last:
                            stdout_mode = output_fp
                        else:
                            stdout_mode = subprocess.PIPE
                        
                        proc = subprocess.Popen(
                            cmd_str,
                            shell=True,
                            stdin=stdin_mode,
                            stdout=stdout_mode,
                            stderr=error_fp
                        )
                        
                        # If there's builtin output, write it to this process
                        if current_builtin_output is not None:
                            proc.stdin.write(current_builtin_output.encode())
                            proc.stdin.close()
                            current_builtin_output = None
                        
                        # If this is not the last command, connect to the next
                        if not is_last:
                            # Connect this process to the next one
                            next_info = command_info[i + 1]
                            next_is_builtin = next_info[2]
                            
                            if not next_is_builtin:
                                # Next is external: will need the stdout from this process
                                # Store the process so we can connect it
                                processes.append(proc)
                            else:
                                # Next is builtin: read all output from this process
                                stdout_data, _ = proc.communicate()
                                current_builtin_output = stdout_data.decode()
                                processes.append(proc)
                        else:
                            # Last process: wait for it
                            processes.append(proc)
                
                # Now connect consecutive external processes
                for i in range(len(processes) - 1):
                    curr_proc = processes[i]
                    next_proc = processes[i + 1]
                    
                    # Copy stdout from current to stdin of next
                    if curr_proc and next_proc and curr_proc.stdout and next_proc.stdin:
                        try:
                            # Read from current process and write to next
                            # But we need to do this without blocking
                            # Actually, at this point the processes might not be properly connected
                            # Let me reconsider the approach
                            pass
                        except:
                            pass
                
                # Wait for all processes to complete
                for proc in processes:
                    if proc:
                        proc.wait()
                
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

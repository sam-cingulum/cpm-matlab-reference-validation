function entry = capture_entry(root)
% Startup custody for the effective-MKL gate (owner ruling, 29 Nov 2026).
% The initial process environment (/proc/self/environ) must be exactly
% MKL_NUM_THREADS=1, OMP_NUM_THREADS=1, MKL_CBWR=COMPATIBLE. Current
% OMP_NUM_THREADS and MKL_CBWR must be exact; current MKL_NUM_THREADS is
% recorded only, because genuine MATLAB clears it (run 46140403066). The
% effective one-thread and CBWR proof is the loaded-provider probe.
% argv census: exactly one -singleCompThread, exactly one -batch, no -r.
% Whether the token after -batch has the form of the pinned helper 9450d17e
% (MATCH, MISMATCH, ABSENT or AMBIGUOUS) is recorded only, because no genuine
% run has shown MATLAB's own unredacted token. The token itself is never written.
% No secret capture: only allowlisted keys, flag counts and that form are written.
cmdline_status='OK'; argv={};
fid=fopen('/proc/self/cmdline','rb');
if fid<0
    cmdline_status='UNREADABLE';
else
    cmdline=fread(fid,Inf,'*uint8').'; fclose(fid);
    if isempty(cmdline) || cmdline(end)~=0
        cmdline_status='MALFORMED';
    else
        argv=strsplit(char(cmdline(1:end-1)),char(0),'CollapseDelimiters',false);
        if isempty(argv{1}); cmdline_status='NO_EXECUTABLE'; end
        argv=argv(2:end);
    end
end
census_flags={'-singleCompThread','-batch','-r','-nodesktop','-nosplash','-noAppIcon', ...
    '-nojvm','-nodisplay','-logfile','-sd','-useStartupFolderPref','-softwareopengl'};
census_counts=zeros(1,numel(census_flags));
for j=1:numel(census_flags); census_counts(j)=sum(strcmp(argv,census_flags{j})); end
other_count=numel(argv)-sum(census_counts);
helper_command=['^setenv\(''MW_ORIG_WORKING_FOLDER'',cd\(''/tmp/run_matlab_command-[A-Za-z0-9]{6}''\)\); ', ...
    'command_[0-9a-f]{8}_[0-9a-f]{4}_[0-9a-f]{4}_[0-9a-f]{4}_[0-9a-f]{12}$'];
batch_at=find(strcmp(argv,'-batch'));
batch_command='ABSENT';
if numel(batch_at)>1
    batch_command='AMBIGUOUS';
elseif isscalar(batch_at) && batch_at<numel(argv)
    batch_command='MISMATCH';
    if ~isempty(regexp(argv{batch_at+1},helper_command,'once')); batch_command='MATCH'; end
end
fid=fopen(fullfile(root,'out','argv_census.tsv'),'w'); assert(fid>=0,'Cannot record MATLAB argv census');
fprintf(fid,'cmdline\t%s\n',cmdline_status);
if ~strcmp(cmdline_status,'OK'); fclose(fid); end
assert(strcmp(cmdline_status,'OK'),'MATLAB process command line %s',cmdline_status);
fprintf(fid,'argc\t%d\n',numel(argv)+1);
for j=1:numel(census_flags); fprintf(fid,'flag\t%s\t%d\n',census_flags{j},census_counts(j)); end
fprintf(fid,'other\t%d\n',other_count);
fprintf(fid,'batch_command\t%s\n',batch_command);
fclose(fid);
keys={'MKL_NUM_THREADS','OMP_NUM_THREADS','MKL_CBWR'};
expected={'1','1','COMPATIBLE'};
fid=fopen('/proc/self/environ','rb'); assert(fid>=0,'Initial process environment unavailable');
raw=char(fread(fid,Inf,'*uint8').'); fclose(fid);
parts=strsplit(raw,char(0));
initial=cell(1,3); current=cell(1,3);
for j=1:3
    prefix=[keys{j},'=']; found=parts(startsWith(parts,prefix));
    assert(numel(found)==1,'Missing or duplicate initial process control');
    initial{j}=found{1}(numel(prefix)+1:end);
    current{j}=getenv(keys{j});
end
single_count=census_counts(1); batch_count=census_counts(2); r_count=census_counts(3);
threads=maxNumCompThreads;
fid=fopen(fullfile(root,'out','original_cpu.txt'),'a'); assert(fid>=0);
for j=1:3
    fprintf(fid,'MATLAB initial %s=%s\n',keys{j},initial{j});
    fprintf(fid,'MATLAB current %s=%s\n',keys{j},current{j});
end
fprintf(fid,'MATLAB entry maxNumCompThreads=%d\n',threads);
fprintf(fid,'MATLAB entry argv -singleCompThread count=%d\n',single_count);
fprintf(fid,'MATLAB entry argv -batch count=%d\n',batch_count);
fprintf(fid,'MATLAB entry argv -r count=%d\n',r_count);
fprintf(fid,'MATLAB entry argv -batch command=%s\n',batch_command);
fclose(fid);
assert(isequal(initial,expected),'Initial MATLAB process environment mismatch');
assert(isequal(current(2:3),expected(2:3)),'Current MATLAB process environment mismatch');
assert(threads==1,'A single computational thread is required at entry');
assert(single_count==1,'Exactly one -singleCompThread argument required');
assert(batch_count==1,'Exactly one -batch argument required');
assert(r_count==0,'The -r startup route is not allowed');
entry=struct('proc_mkl_num_threads',initial{1},'proc_omp_num_threads',initial{2}, ...
    'proc_mkl_cbwr',initial{3},'current_entry_mkl_num_threads',current{1}, ...
    'argv_single_comp_thread_count',single_count,'argv_batch_count',batch_count, ...
    'argv_r_count',r_count,'argv_argc',numel(argv)+1,'argv_batch_command',batch_command, ...
    'run_attempt',getenv('GITHUB_RUN_ATTEMPT'),'public_ref',getenv('GITHUB_REF'), ...
    'job_key',getenv('GITHUB_JOB'),'job_os',getenv('CPM_MATRIX_OS'));
assert(~isempty(regexp(entry.run_attempt,'^[1-9][0-9]*$','once')));
assert(strcmp(entry.job_key,'original-only'));
assert(any(strcmp(entry.job_os,{'ubuntu-22.04','ubuntu-24.04'})));
end

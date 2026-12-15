function run_v1446(session)
% V1446 thread lane (record only; lead ruling m1a276d61f94caea): one fresh MATLAB session per setting, started
% without -singleCompThread. S0 and S0b keep MATLAB's default thread count; S1, S2, S4 and S4b set it with
% maxNumCompThreads(N) before any case and refuse the session unless it reads back N. Every case runs three times
% in the session (words_1..3). The record says what was set and read; it classifies nothing.
assert(exist('OCTAVE_VERSION','builtin')==0);
assert(strcmp(version,'26.2.0.3433840 (R2026b) Update 1'));
want=struct('S0',0,'S0b',0,'S1',1,'S2',2,'S4',4,'S4b',4);
assert(ischar(session) && isfield(want,session),'unknown session');
root=fileparts(mfilename('fullpath'));
out=fullfile(root,'out',session); assert(~exist(out,'dir'),'session %s already ran',session); mkdir(out);
rec=fopen(fullfile(out,'threads_record.txt'),'w'); assert(rec>0);
fprintf(rec,'session\t%s\nrequested\t%d\n',session,want.(session));
fprintf(rec,'numcores\t%d\n',feature('numcores'));
entry=maxNumCompThreads;
fprintf(rec,'entry_maxNumCompThreads\t%d\n',entry);
for k={'MKL_NUM_THREADS','OMP_NUM_THREADS','MKL_CBWR'}
    fprintf(rec,'getenv_%s\t%s\n',k{1},getenv(k{1}));
end
fid=fopen('/proc/self/cmdline','rb'); assert(fid>=0);
args=strsplit(char(fread(fid,Inf,'*uint8').'),char(0)); fclose(fid);
nsingle=sum(strcmp(args,'-singleCompThread'));
fprintf(rec,'argv_singleCompThread\t%d\n',nsingle);
assert(nsingle==0,'the thread lane starts MATLAB without -singleCompThread');
assert(strcmp(getenv('MKL_CBWR'),'COMPATIBLE'));
lastwarn('','');
if want.(session)>0; maxNumCompThreads(want.(session)); end
[wmsg,wid]=lastwarn;
set_to=maxNumCompThreads;
fprintf(rec,'after_set_maxNumCompThreads\t%d\nset_warning_id\t%s\nset_warning\t%s\n',set_to,wid,strrep(wmsg,newline,' '));
if want.(session)>0
    assert(set_to==want.(session),'maxNumCompThreads read back %d, not %d',set_to,want.(session));
end
bad={};
for fn={'sum','reshape','transpose','jsondecode','fileread','fread','typecast','evalc','lastwarn','maxNumCompThreads'}
    w=which(fn{1}); fprintf('which %s: %s\n',fn{1},w);
    if ~(startsWith(w,matlabroot)||contains(w,'built-in')); bad{end+1}=sprintf('%s (which: "%s")',fn{1},w); end %#ok<AGROW>
end
assert(isempty(bad),'missing or shadowed: %s',strjoin(bad,', '));
assert(strcmp(which('capture_v1446'),fullfile(root,'capture_v1446.m')),'capture_v1446 is shadowed');
warning('off','backtrace');
input=fullfile(root,'input');
for rep=1:3
    assert(maxNumCompThreads==set_to,'the thread count changed during the session');
    assert(capture_v1446(input,out,rep)==222);
end
final=maxNumCompThreads;
fprintf(rec,'final_maxNumCompThreads\t%d\n',final);
assert(final==set_to,'the thread count changed during the session');
[~,cpu]=system('lscpu'); [~,np]=system('nproc'); [~,un]=system('uname -a');
fprintf(rec,'nproc\t%s\nuname\t%s\n',strtrim(np),strtrim(un));
fprintf(rec,'lscpu_begin\n%slscpu_end\n',cpu);
fprintf(rec,'release\t%s\nrun_id\t%s\npublic_commit\t%s\nrun_attempt\t%s\njob_os\t%s\n',version, ...
    getenv('GITHUB_RUN_ID'),getenv('GITHUB_SHA'),getenv('GITHUB_RUN_ATTEMPT'),getenv('CPM_MATRIX_OS'));
fprintf(rec,'record_end\n');
assert(fclose(rec)==0);
end

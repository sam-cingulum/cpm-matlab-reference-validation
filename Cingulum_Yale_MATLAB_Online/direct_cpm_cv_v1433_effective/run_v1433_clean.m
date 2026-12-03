function run_v1433_clean()
% The clean run (Sam, 30 Nov 2026): run_v1433.m of the registered suite, with no warm-up, MEX compile, probe or
% addpath. The README lists each difference. Current MKL_NUM_THREADS is recorded only (MATLAB clears it).
% Fresh input holdout: only original MATLAB is executed here.
assert(exist('OCTAVE_VERSION','builtin')==0);
assert(strcmp(version,'26.2.0.3433840 (R2026b) Update 1'));
% Capture the initial MATLAB thread limit before making any changes.
initial_threads=maxNumCompThreads;
initial_mkl=getenv('MKL_NUM_THREADS'); initial_omp=getenv('OMP_NUM_THREADS');
initial_cbwr=getenv('MKL_CBWR');
assert(initial_threads==1 && strcmp(initial_omp,'1') && strcmp(initial_cbwr,'COMPATIBLE'));
for fn={'corr','robustfit','nanmean','qr','mldivide','randperm','rng'}
    assert(startsWith(which(fn{1}),matlabroot)||contains(which(fn{1}),'built-in'),'%s is shadowed',fn{1});
end

% Keep warning identifiers/messages and console; suppress caller-specific backtraces in both processes.
warning('off','backtrace');
root=fileparts(mfilename('fullpath'));
for fn={'cpm_cv','cpm_train','cpm_test','capture_direct_cv','capture_repeat'}
    assert(strcmp(which(fn{1}),fullfile(root,[fn{1},'.m'])), '%s is shadowed',fn{1});
end
entry=clean_entry(root);
out=fullfile(root,'out_clean'); if ~exist(out,'dir'); mkdir(out); end
input=fullfile(root,'input');
metadata=jsondecode(fileread(fullfile(input,'cases.json')));
cases=metadata.cases;
mode=getenv('CPM_V1433_MODE');
assert(any(strcmp(mode,{'holdout','smoke'})));
expected=29; if strcmp(mode,'smoke'); expected=4; end
assert(strcmp(metadata.mode,mode));
assert(numel(cases)==expected);
for rep=1:2
    assert(maxNumCompThreads==1);
    capture_repeat(input,out,rep);
end
final_threads=maxNumCompThreads;
final_mkl=getenv('MKL_NUM_THREADS'); final_omp=getenv('OMP_NUM_THREADS');
final_cbwr=getenv('MKL_CBWR');
assert(final_threads==1 && strcmp(final_omp,'1') && strcmp(final_cbwr,'COMPATIBLE'));
prov=struct('classification',['V1433_DIRECT_CPM_CV_',upper(mode)],'V12','SEALED', ...
    'release',version,'blas',version('-blas'),'lapack',version('-lapack'), ...
    'mkl_cbwr',final_cbwr,'initial_mkl_cbwr',initial_cbwr, ...
    'initial_threads',initial_threads,'final_threads',final_threads, ...
    'initial_mkl_num_threads',initial_mkl,'final_mkl_num_threads',final_mkl, ...
    'initial_omp_num_threads',initial_omp,'final_omp_num_threads',final_omp, ...
    'run_id',getenv('GITHUB_RUN_ID'),'public_commit',getenv('GITHUB_SHA'), ...
    'cases',numel(cases));
names=fieldnames(entry);
for j=1:numel(names); prov.(names{j})=entry.(names{j}); end
[~,cpu]=system('lscpu'); prov.lscpu=cpu;
f=fopen(fullfile(out,'provenance.json'),'w'); assert(f>0); fprintf(f,'%s\n',jsonencode(prov)); fclose(f);
run_receipt(out,'clean');
end

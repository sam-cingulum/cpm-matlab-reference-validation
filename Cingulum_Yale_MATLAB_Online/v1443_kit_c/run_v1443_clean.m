function run_v1443_clean()
% The clean run (Sam, 30 Nov 2026): run_v1443.m of the registered suite, with no warm-up, MEX compile, probe or
% addpath. The README lists each difference. Current MKL_NUM_THREADS is recorded only (MATLAB clears it).
% V1443 Kit C: only original MATLAB built-ins and Yale's unchanged T2Hot2ihe are executed here.
assert(exist('OCTAVE_VERSION','builtin')==0);
assert(strcmp(version,'26.2.0.3433840 (R2026b) Update 1'));
% Capture the initial MATLAB thread limit before making any changes.
initial_threads=maxNumCompThreads;
initial_mkl=getenv('MKL_NUM_THREADS'); initial_omp=getenv('OMP_NUM_THREADS');
initial_cbwr=getenv('MKL_CBWR');
assert(initial_threads==1 && strcmp(initial_omp,'1') && strcmp(initial_cbwr,'COMPATIBLE'));
% Every MATLAB function Kit C calls, listed and checked together (lead ruling, V1440 run 1): print where each
% resolves, then fail once with the full list of missing or shadowed ones.
bad={};
for fn={'robustfit','mldivide','regress','qr','corr','partialcorr','tiedrank','lasso','cvpartition','rng','rand', ...
        'cov','mean','chi2cdf','inv','hex2num','typecast','evalc','lastwarn'}
    w=which(fn{1}); fprintf('which %s: %s\n',fn{1},w);
    if ~(startsWith(w,matlabroot)||contains(w,'built-in')); bad{end+1}=sprintf('%s (which: "%s")',fn{1},w); end %#ok<AGROW>
end
assert(isempty(bad),'missing or shadowed: %s',strjoin(bad,', '));

% Keep warning identifiers/messages and console; suppress caller-specific backtraces in both processes.
warning('off','backtrace');
root=fileparts(mfilename('fullpath'));
for fn={'T2Hot2ihe','capture_v1443'}
    assert(strcmp(which(fn{1}),fullfile(root,[fn{1},'.m'])), '%s is shadowed',fn{1});
end
entry=clean_entry(root);
out=fullfile(root,'out_clean'); if ~exist(out,'dir'); mkdir(out); end
input=fullfile(root,'input');
mode=getenv('CPM_V1443_MODE');
assert(any(strcmp(mode,{'holdout','smoke'})));
expected=186; if strcmp(mode,'smoke'); expected=69; end
for rep=1:2
    assert(maxNumCompThreads==1);
    assert(capture_v1443(input,out,rep)==expected);
end
final_threads=maxNumCompThreads;
final_mkl=getenv('MKL_NUM_THREADS'); final_omp=getenv('OMP_NUM_THREADS');
final_cbwr=getenv('MKL_CBWR');
assert(final_threads==1 && strcmp(final_omp,'1') && strcmp(final_cbwr,'COMPATIBLE'));
prov=struct('classification',['V1443_KIT_C_',upper(mode)],'V12','SEALED', ...
    'release',version,'blas',version('-blas'),'lapack',version('-lapack'), ...
    'mkl_cbwr',final_cbwr,'initial_mkl_cbwr',initial_cbwr, ...
    'initial_threads',initial_threads,'final_threads',final_threads, ...
    'initial_mkl_num_threads',initial_mkl,'final_mkl_num_threads',final_mkl, ...
    'initial_omp_num_threads',initial_omp,'final_omp_num_threads',final_omp, ...
    'run_id',getenv('GITHUB_RUN_ID'),'public_commit',getenv('GITHUB_SHA'), ...
    'cases',expected);
names=fieldnames(entry);
for j=1:numel(names); prov.(names{j})=entry.(names{j}); end
[~,cpu]=system('lscpu'); prov.lscpu=cpu;
f=fopen(fullfile(out,'provenance.json'),'w'); assert(f>0); fprintf(f,'%s\n',jsonencode(prov)); fclose(f);
run_receipt(out,'clean');
end

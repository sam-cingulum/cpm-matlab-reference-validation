function run_y36()
% Yale36 disclosed-input reference run: the six original Yale entry points on the public pack inputs.
assert(exist('OCTAVE_VERSION','builtin')==0);
assert(strcmp(version,'26.2.0.3433840 (R2026b) Update 1'));
% Capture the initial MATLAB thread limit before making any changes.
initial_threads=maxNumCompThreads;
% Owner ruling 29 Nov 2026: current MKL_NUM_THREADS is recorded only (MATLAB
% clears it); the loaded-provider probe below is the effective thread proof.
initial_mkl=getenv('MKL_NUM_THREADS'); initial_omp=getenv('OMP_NUM_THREADS');
initial_cbwr=getenv('MKL_CBWR');
assert(initial_threads==1 && strcmp(initial_omp,'1') && strcmp(initial_cbwr,'COMPATIBLE'));
% The original Yale sources at the commits the workflow checked out (YALE_CPM_COMMIT, YALE_OHBM_COMMIT), each
% resolving to its own file, then every MathWorks function they reach, after the Yale folders are on the path
% so a Yale file can't shadow one unseen (run_yale36_original_only.m's two checks).
upstream=fullfile(fileparts(mfilename('fullpath')),'upstream');
addpath(fullfile(upstream,'yale-cpm','matlab','func'));
addpath(fullfile(upstream,'yale-cpm','matlab','misc'));
addpath(fullfile(upstream,'yale-ohbm'));
required={'cpm_main',fullfile(upstream,'yale-cpm','matlab','func','cpm_main.m');
    'cpm_cv',fullfile(upstream,'yale-cpm','matlab','func','cpm_cv.m');
    'ridgeCPM',fullfile(upstream,'yale-cpm','matlab','misc','ridgeCPM.m');
    'ridgeCPM_PCA',fullfile(upstream,'yale-cpm','matlab','misc','ridgeCPM_PCA.m');
    'kfold_cpm_withmatrix',fullfile(upstream,'yale-ohbm','kfold_cpm_withmatrix.m');
    'kfold_cpm_partial_withmatrix',fullfile(upstream,'yale-ohbm','kfold_cpm_partial_withmatrix.m')};
for j=1:size(required,1)
    assert(strcmp(which(required{j,1}),required{j,2}),'Unexpected source for %s',required{j,1});
end
assert(~isempty(ver('stats')),'Statistics and Machine Learning Toolbox required');
% Every MATLAB function Y36 calls, listed and checked together (lead ruling, V1440 run 1): print where each
% resolves, then fail once with the full list of missing or shadowed ones.
bad={};
for fn={'corr','partialcorr','robustfit','lasso','pca','regress','rng','randperm','num2hex','jsonencode','evalc','lastwarn','load','regexprep'}
    w=which(fn{1}); fprintf('which %s: %s\n',fn{1},w);
    if ~(startsWith(w,matlabroot)||contains(w,'built-in')); bad{end+1}=sprintf('%s (which: "%s")',fn{1},w); end %#ok<AGROW>
end
assert(isempty(bad),'missing or shadowed: %s',strjoin(bad,', '));

% Keep warning identifiers/messages and console; suppress caller-specific backtraces in both processes.
% The yale36 driver's warning policy (all on, verbose, no backtrace), so each transcript is its grammar's.
warning('on','all');
warning('off','backtrace');
warning('on','verbose');
root=fileparts(mfilename('fullpath'));
for fn={'capture_y36'}
    assert(strcmp(which(fn{1}),fullfile(root,[fn{1},'.m'])), '%s is shadowed',fn{1});
end
entry=capture_entry(root);
out=fullfile(root,'out'); if ~exist(out,'dir'); mkdir(out); end
input=fullfile(root,'input');
mode=getenv('CPM_Y36_MODE');
assert(strcmp(mode,'record'));
expected=36;
% Warm-up first, before the probe MEX is compiled or called: MATLAB maps mkl.so lazily, and the wrapper
% libraries (libmwblas, libmwlapack) fill their dispatch vectors at the first call of each entry point. The same
% workload is run again after the last probe; verify_effective.py requires the two files to be equal bytes.
effective_warmup(fullfile(out,'warmup_before.bin'));
probe_dir=fullfile(tempdir,'y36_effective_mkl_probe'); if ~exist(probe_dir,'dir'); mkdir(probe_dir); end
mex('-R2018a','-ldl','-outdir',probe_dir,'-output','mkl_probe',fullfile(root,'mkl_probe.c'));
mex('-R2018a','-ldl','-outdir',probe_dir,'-output','wrapper_target',fullfile(root,'wrapper_target.c'));
addpath(probe_dir);
assert(strcmp(which('mkl_probe'),fullfile(probe_dir,['mkl_probe.',mexext])),'Unexpected MKL probe');
assert(strcmp(which('wrapper_target'),fullfile(probe_dir,['wrapper_target.',mexext])),'Unexpected wrapper-target probe');
mkl_probe(matlabroot,fullfile(out,'mkl_before.tsv'));
[provider_before,dynamic_before]=check_effective_mkl(fullfile(out,'mkl_before.tsv'));
wrapper_target(matlabroot,provider_before,fullfile(out,'wrapper_before.tsv'));
for rep=1:2
    assert(maxNumCompThreads==1);
    assert(capture_y36(input,out,rep)==expected);
end
final_threads=maxNumCompThreads;
final_mkl=getenv('MKL_NUM_THREADS'); final_omp=getenv('OMP_NUM_THREADS');
final_cbwr=getenv('MKL_CBWR');
assert(final_threads==1 && strcmp(final_omp,'1') && strcmp(final_cbwr,'COMPATIBLE'));
mkl_probe(matlabroot,fullfile(out,'mkl_after.tsv'));
[provider_after,dynamic_after]=check_effective_mkl(fullfile(out,'mkl_after.tsv'));
wrapper_target(matlabroot,provider_after,fullfile(out,'wrapper_after.tsv'));
effective_warmup(fullfile(out,'warmup_after.bin'));
assert(strcmp(dynamic_before,dynamic_after),'MKL dynamic flag changed');
assert(strcmp(provider_before,provider_after),'Effective MKL provider changed');
prov=struct('classification',['YALE36_CI_',upper(mode)],'V12','SEALED', ...
    'release',version,'blas',version('-blas'),'lapack',version('-lapack'), ...
    'mkl_cbwr',final_cbwr,'initial_mkl_cbwr',initial_cbwr, ...
    'initial_threads',initial_threads,'final_threads',final_threads, ...
    'initial_mkl_num_threads',initial_mkl,'final_mkl_num_threads',final_mkl, ...
    'initial_omp_num_threads',initial_omp,'final_omp_num_threads',final_omp, ...
    'effective_mkl_gate','pinned_provider_internal_getters_cbwr_auto_v2','expected_cbwr_effective_mode',2, ...
    'mkl_provider',provider_before,'run_id',getenv('GITHUB_RUN_ID'),'public_commit',getenv('GITHUB_SHA'), ...
    'cases',expected);
names=fieldnames(entry);
for j=1:numel(names); prov.(names{j})=entry.(names{j}); end
[~,cpu]=system('lscpu'); prov.lscpu=cpu;
f=fopen(fullfile(out,'provenance.json'),'w'); assert(f>0); fprintf(f,'%s\n',jsonencode(prov)); fclose(f);
run_receipt(out,'probed');
end

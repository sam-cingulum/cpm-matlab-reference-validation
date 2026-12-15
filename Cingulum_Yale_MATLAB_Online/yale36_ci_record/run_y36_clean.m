function run_y36_clean()
% The clean run (Sam, 30 Nov 2026): run_y36.m of the registered suite, with no warm-up, MEX compile or probe. It
% adds only the pinned Yale source folders to the path, never the probe folder. The README lists each difference.
% Current MKL_NUM_THREADS is recorded only (MATLAB clears it).
% Yale36 disclosed-input reference run: the six original Yale entry points on the public pack inputs.
assert(exist('OCTAVE_VERSION','builtin')==0);
assert(strcmp(version,'26.2.0.3433840 (R2026b) Update 1'));
% Capture the initial MATLAB thread limit before making any changes.
initial_threads=maxNumCompThreads;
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
entry=clean_entry(root);
out=fullfile(root,'out_clean'); if ~exist(out,'dir'); mkdir(out); end
input=fullfile(root,'input');
mode=getenv('CPM_Y36_MODE');
assert(strcmp(mode,'record'));
expected=36;
for rep=1:2
    assert(maxNumCompThreads==1);
    assert(capture_y36(input,out,rep)==expected);
end
final_threads=maxNumCompThreads;
final_mkl=getenv('MKL_NUM_THREADS'); final_omp=getenv('OMP_NUM_THREADS');
final_cbwr=getenv('MKL_CBWR');
assert(final_threads==1 && strcmp(final_omp,'1') && strcmp(final_cbwr,'COMPATIBLE'));
prov=struct('classification',['YALE36_CI_',upper(mode)],'V12','SEALED', ...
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

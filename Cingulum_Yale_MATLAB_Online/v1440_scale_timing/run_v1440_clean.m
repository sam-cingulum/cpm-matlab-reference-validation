function run_v1440_clean()
% V1440 TIMING ONLY (synthetic, unregistered, certifies nothing). The clean run: run_v1440.m with no warm-up, MEX
% compile, probe or probe-folder addpath, as V1433's run_v1433_clean.m (Sam, 30 Nov 2026). One repetition of the
% job's case group (CPM_V1440_GROUP); time_cases.m times it. Current MKL_NUM_THREADS is recorded only.
assert(exist('OCTAVE_VERSION','builtin')==0);
assert(strcmp(version,'26.2.0.3433840 (R2026b) Update 1'));
% Capture the initial MATLAB thread limit before making any changes.
initial_threads=maxNumCompThreads;
initial_mkl=getenv('MKL_NUM_THREADS'); initial_omp=getenv('OMP_NUM_THREADS');
initial_cbwr=getenv('MKL_CBWR');
assert(initial_threads==1 && strcmp(initial_omp,'1') && strcmp(initial_cbwr,'COMPATIBLE'));
bad={};
for fn={'corr','partialcorr','regress','robustfit','lasso','crossvalind','cvpartition','pca','polyfit','squareform','nanmean','qr','mldivide','randperm','rng'}
    w=which(fn{1}); fprintf('which %s: %s\n',fn{1},w);
    if ~(startsWith(w,matlabroot)||contains(w,'built-in')); bad{end+1}=sprintf('%s (which: "%s")',fn{1},w); end %#ok<AGROW>
end
assert(isempty(bad),'missing or shadowed: %s',strjoin(bad,', '));

% Keep warning identifiers/messages and console; suppress caller-specific backtraces in both processes.
warning('off','backtrace');
root=fileparts(mfilename('fullpath'));
assert(strcmp(which('time_cases'),fullfile(root,'time_cases.m')),'time_cases is shadowed');
entry=clean_entry(root);
out=fullfile(root,'out_clean'); if ~exist(out,'dir'); mkdir(out); end
metadata=jsondecode(fileread(fullfile(root,'cases.json')));
cases=metadata.cases; if isstruct(cases); cases=num2cell(cases); end
group=getenv('CPM_V1440_GROUP');
assert(any(strcmp(group,{'1','2','3','4','5','6','7','8'})));
cases=cases(cellfun(@(c) c.group==str2double(group),cases));
assert(maxNumCompThreads==1);
time_cases(root,out,1);
final_threads=maxNumCompThreads;
final_mkl=getenv('MKL_NUM_THREADS'); final_omp=getenv('OMP_NUM_THREADS');
final_cbwr=getenv('MKL_CBWR');
assert(final_threads==1 && strcmp(final_omp,'1') && strcmp(final_cbwr,'COMPATIBLE'));
prov=struct('classification',['V1440_SCALE_TIMING_ONLY_G',group],'V12','SEALED', ...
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

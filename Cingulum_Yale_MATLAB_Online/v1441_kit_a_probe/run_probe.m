function run_probe()
% V1441 Kit A DISCLOSED PROBE (certifies nothing): one original MATLAB process runs probe_v1441 for this job's
% part. Same release, thread and CBWR asserts as run_v1441.m; the effective MKL provider is recorded before and
% after (Kit A's own effective_warmup, mkl_probe and check_effective_mkl, pinned by the workflow) so H4/H5 can be
% read passively. No pair gate: nothing here is a certification record.
assert(exist('OCTAVE_VERSION','builtin')==0);
assert(strcmp(version,'26.2.0.3433840 (R2026b) Update 1'));
initial_threads=maxNumCompThreads;
initial_omp=getenv('OMP_NUM_THREADS'); initial_cbwr=getenv('MKL_CBWR');
assert(initial_threads==1 && strcmp(initial_omp,'1') && strcmp(initial_cbwr,'COMPATIBLE'));
bad={};
for fn={'corr','partialcorr','regress','qr','mldivide','randperm','rng','triu','sum','reshape','round', ...
        'jsondecode','fread','typecast','unicode2native','lastwarn','addpath','rmpath','diary','num2hex','norm'}
    w=which(fn{1}); fprintf('which %s: %s\n',fn{1},w);
    if ~(startsWith(w,matlabroot)||contains(w,'built-in')); bad{end+1}=sprintf('%s (which: "%s")',fn{1},w); end %#ok<AGROW>
end
assert(isempty(bad),'missing or shadowed: %s',strjoin(bad,', '));
warning('off','backtrace');
root=fileparts(mfilename('fullpath'));
kit=fullfile(fileparts(root),'v1441_kit_a');
assert(strcmp(which('probe_v1441'),fullfile(root,'probe_v1441.m')),'probe_v1441 is shadowed');
out=fullfile(root,'out'); if ~exist(out,'dir'); mkdir(out); end
addpath(kit);
effective_warmup(fullfile(out,'warmup_before.bin'));
probe_dir=fullfile(tempdir,'v1441_probe_mkl'); if ~exist(probe_dir,'dir'); mkdir(probe_dir); end
mex('-R2018a','-ldl','-outdir',probe_dir,'-output','mkl_probe',fullfile(kit,'mkl_probe.c'));
addpath(probe_dir);
mkl_probe(matlabroot,fullfile(out,'mkl_before.tsv'));
[provider_before,dynamic_before]=check_effective_mkl(fullfile(out,'mkl_before.tsv'));
rmpath(kit);
n=probe_v1441(kit,fullfile(root,'rust_export'),out);
assert(maxNumCompThreads==1);
addpath(kit);
mkl_probe(matlabroot,fullfile(out,'mkl_after.tsv'));
[provider_after,dynamic_after]=check_effective_mkl(fullfile(out,'mkl_after.tsv'));
effective_warmup(fullfile(out,'warmup_after.bin'));
rmpath(kit);
prov=struct('classification','V1441_KIT_A_DISCLOSED_PROBE_CERTIFIES_NOTHING','part',getenv('CPM_V1441_PROBE_PART'), ...
    'release',version,'blas',version('-blas'),'lapack',version('-lapack'), ...
    'mkl_cbwr',getenv('MKL_CBWR'),'threads',maxNumCompThreads, ...
    'mkl_provider_before',provider_before,'mkl_provider_after',provider_after, ...
    'mkl_dynamic_before',dynamic_before,'mkl_dynamic_after',dynamic_after, ...
    'run_id',getenv('GITHUB_RUN_ID'),'run_attempt',getenv('GITHUB_RUN_ATTEMPT'), ...
    'public_commit',getenv('GITHUB_SHA'),'job_os',getenv('CPM_MATRIX_OS'),'cases',n);
[~,cpu]=system('lscpu'); prov.lscpu=cpu;
f=fopen(fullfile(out,'provenance.json'),'w'); assert(f>0); fprintf(f,'%s\n',jsonencode(prov)); fclose(f);
end

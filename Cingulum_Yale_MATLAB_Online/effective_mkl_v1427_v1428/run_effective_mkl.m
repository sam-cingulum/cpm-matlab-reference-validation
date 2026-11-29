function run_effective_mkl(arm)
% Three separate processes, identical synthetic inputs; no holdout or setter.
assert(any(strcmp(arm,{'uninstrumented','query-only','verbose-only'})));
root=fileparts(mfilename('fullpath'));
out=fullfile(root,'out');
log=fullfile(out,'entry.txt');
mark(log,['arm=',arm]);
mark(log,'MATLAB function entered');
mark(log,['version=',version]);
assert(exist('OCTAVE_VERSION','builtin')==0);
assert(strcmp(version,'26.2.0.3433840 (R2026b) Update 1'));
snapshot(out,log,'entry');
fid=fopen('/proc/self/cmdline','rb'); assert(fid>=0);
args=strsplit(char(fread(fid,Inf,'*uint8').'),char(0)); fclose(fid);
mark(log,sprintf('argv -singleCompThread count=%d',sum(strcmp(args,'-singleCompThread'))));
mark(log,sprintf('argv -batch count=%d',sum(strcmp(args,'-batch'))));
assert(sum(strcmp(args,'-singleCompThread'))==1 && sum(strcmp(args,'-batch'))==1);
if strcmp(arm,'query-only')
    mark(log,'compiling read-only MEX probe');
    mex('-R2018a','-ldl','-output','mkl_probe',fullfile(root,'mkl_probe.c'));
    snapshot(out,log,'after_mex_compile');
    mkl_probe(matlabroot,fullfile(out,'mkl_before.tsv'));
    snapshot(out,log,'after_query');
end

% Exact deterministic inputs; save every binary64 word in little-endian order.
a=reshape(mod(1:1024^2,97),1024,1024)/97;
b=reshape(mod(1:1024^2,89),1024,1024)/89;
u=(mod(1:32768,101)-50)/101;
v=(mod(1:32768,107)-53)/107;
x=reshape(mod(1:256*96,113)-56,256,96)/113;
x(1:96,:)=x(1:96,:)+4*eye(96);
% Symmetric strictly diagonally dominant SPD input, no BLAS construction.
t=reshape(mod(1:128^2,127)-63,128,128)/127;
s=t+t.'+256*eye(128);
write_words(out,'input-gemm-a',a); write_words(out,'input-gemm-b',b);
write_words(out,'input-dot-u',u); write_words(out,'input-dot-v',v);
write_words(out,'input-qr',x); write_words(out,'input-chol',s);
for rep=1:2
    for kernel={'gemm','dot','qr','chol'}
        name=kernel{1};
        mark(log,sprintf('BEGIN_KERNEL %s rep=%d',name,rep));
        switch name
            case 'gemm'
                c=a*b;
                write_words(out,sprintf('gemm-r%d',rep),c);
            case 'dot'
                d=dot(u,v);
                write_words(out,sprintf('dot-r%d',rep),d);
            case 'qr'
                [q,r]=qr(x,0);
                write_words(out,sprintf('qr-q-r%d',rep),q);
                write_words(out,sprintf('qr-r-r%d',rep),r);
            case 'chol'
                h=chol(s);
                write_words(out,sprintf('chol-r%d',rep),h);
        end
        mark(log,sprintf('END_KERNEL %s rep=%d',name,rep));
    end
    snapshot(out,log,sprintf('after_rep%d',rep));
end
if strcmp(arm,'query-only')
    mkl_probe(matlabroot,fullfile(out,'mkl_after.tsv'));
    snapshot(out,log,'after_final_query');
end
snapshot(out,log,'exit');
mark(log,'EFFECTIVE_MKL_DIAGNOSTIC_COMPLETE');
end

function write_words(out,name,value)
fid=fopen(fullfile(out,[name,'.bin']),'wb','ieee-le'); assert(fid>=0);
n=fwrite(fid,typecast(value(:),'uint64'),'uint64');
status=fclose(fid);
assert(n==numel(value) && status==0);
end

function snapshot(out,log,stage)
mark(log,['stage=',stage]);
mark(log,sprintf('maxNumCompThreads=%d',maxNumCompThreads));
keys={'MKL_NUM_THREADS','OMP_NUM_THREADS','MKL_CBWR','MKL_VERBOSE'};
fid=fopen('/proc/self/environ','rb'); assert(fid>=0);
parts=strsplit(char(fread(fid,Inf,'*uint8').'),char(0)); fclose(fid);
for j=1:numel(keys)
    prefix=[keys{j},'=']; found=parts(startsWith(parts,prefix));
    mark(log,sprintf('initial %s count=%d',keys{j},numel(found)));
    for k=1:numel(found)
        mark(log,['initial ',keys{j},'=',safe_value(found{k}(numel(prefix)+1:end))]);
    end
    mark(log,['MATLAB current ',keys{j},'=',safe_value(getenv(keys{j}))]);
end
% Only MATLAB installation mappings; no unrelated paths or process secrets.
fid=fopen('/proc/self/maps','r'); assert(fid>=0);
target=fopen(fullfile(out,['maps-',stage,'.txt']),'w'); assert(target>=0);
prefix=[matlabroot,'/'];
line=fgetl(fid);
while ischar(line)
    fields=regexp(line,'^\S+\s+\S+\s+\S+\s+\S+\s+\S+\s+(.+)$','tokens','once');
    if ~isempty(fields) && startsWith(fields{1},prefix)
        fprintf(target,'%s\n',line);
    end
    line=fgetl(fid);
end
fclose(fid); fclose(target);
end

function value=safe_value(value)
if isempty(value), value='<empty>'; return; end
if isempty(regexp(value,'^(0|1|COMPATIBLE)$','once')), value='<unexpected redacted>'; end
end

function mark(log,message)
fid=fopen(log,'a'); assert(fid>=0);
fprintf(fid,'%s\n',message); fclose(fid);
fprintf(1,'%s\n',message);
end

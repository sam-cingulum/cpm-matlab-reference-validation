function n=capture_v1452(input,out,rep)
% V1452 dim2 probe: one repetition of every case, genuine MATLAB built-ins only (sum, mean). Each case
% (input/cases.json) builds X from one master vector (input/p_<dist>.bin) by indexing and reshape only:
% element k (0-based, column-major) of X is master(1+mod(offset+k,M)), filled in chunks of at most 8M elements
% along the last dimension. Rows (dim 2) or positions (dim 3) r, 0-based, with mod(r,zero_mod)==zero_rem are
% then set to -0 by assignment. Then one call: sum(X,2), mean(X,2), sum(X,3) or mean(X,3). Output is V1427's
% layout: words_<rep>.bin (the binary64 words of the result, column-major), fields_<rep>.csv
% (case,field,rows,columns,class,word_bytes; the field is always `record_only`: V1452 scores nothing) and
% status_<rep>.tsv (case, returned|error, error id/text, lastwarn id/text, console, all UTF-8 hex or '-').
% Each case's build and call time, and the process's peak resident set so far (VmHWM from /proc/self/status,
% lead m1a277a7b3489c4e), are printed to the job log only; neither reaches a record file. No forecast is read.
files=[fopen(fullfile(out,sprintf('words_%d.bin',rep)),'w','ieee-le'), ...
    fopen(fullfile(out,sprintf('fields_%d.csv',rep)),'w'), ...
    fopen(fullfile(out,sprintf('status_%d.tsv',rep)),'w')];
assert(all(files>0));
fprintf(files(2),'case,field,rows,columns,class,word_bytes\n');
fprintf(files(3),'case\tstatus\terror_id_hex\terror_text_hex\twarning_id_hex\twarning_text_hex\tconsole_hex\n');
P=struct();
for d={'fz','an','cx','az'}
    f=fopen(fullfile(input,['p_',d{1},'.bin']),'r','ieee-le'); assert(f>0);
    assert(strcmp(fread(f,8,'uint8=>char')','CPMDIM01')); m=fread(f,1,'uint64');
    v=fread(f,m,'double'); assert(numel(v)==m);
    assert(isempty(fread(f,1,'uint8'))); fclose(f);
    P.(d{1})=v;
end
negzero=typecast(uint64(0x8000000000000000),'double');
cs=jsondecode(fileread(fullfile(input,'cases.json')));
assert(isstruct(cs));
n=0;
for j=1:numel(cs)
    q=cs(j); assert(q.id==j);
    assert(strcmp(q.class,'record_only'));
    t0=tic;
    X=build(P.(q.dist),q,negzero);
    t1=toc(t0);
    n=n+1;
    [state,eid,emsg,wid,wmsg,console,vals]=call(@() op(q.op,X),1);
    record(files,n,state,eid,emsg,wid,wmsg,console);
    if strcmp(state,'returned')
        assert(numel(vals{1})==q.words,'case %d returned %d words, not %d',n,numel(vals{1}),q.words);
        put(files,n,'record_only',vals{1});
    end
    fprintf('V1452 rep %d case %d %s %s: build %.2f s, total %.2f s, VmHWM %s\n',rep,n,q.op,q.family,t1,toc(t0),vmhwm());
    clear X vals
end
for f=files; fclose(f); end
end

function X=build(v,q,negzero)
m=numel(v);
switch q.op
    case {'sum2','mean2'}; dims=[q.rows,q.cols];
    case {'sum3','mean3'}; dims=[q.a,q.b,q.c];
    otherwise; error('v1452:op','unknown op %s',q.op);
end
if numel(dims)==2; lead=dims(1); else; lead=dims(1)*dims(2); end
last=dims(end);
step=max(1,floor(8388608/lead));
X=zeros(dims);
for s=1:step:last
    e=min(s+step-1,last);
    k=(s-1)*lead+(0:(e-s+1)*lead-1);
    block=reshape(v(1+mod(q.offset+k,m)),[dims(1:end-1),e-s+1]);
    if numel(dims)==2; X(:,s:e)=block; else; X(:,:,s:e)=block; end
end
if q.zero_mod>0
    r=find(mod((0:lead-1)',q.zero_mod)==q.zero_rem);
    if numel(dims)==2
        X(r,:)=negzero;
    else
        [i,jj]=ind2sub(dims(1:2),r);
        for p=1:numel(r); X(i(p),jj(p),:)=negzero; end
    end
end
end

function y=op(name,X)
switch name
    case 'sum2'; y=sum(X,2);
    case 'mean2'; y=mean(X,2);
    case 'sum3'; y=sum(X,3);
    case 'mean3'; y=mean(X,3);
    otherwise; error('v1452:op','unknown op %s',name);
end
end

function [state,eid,emsg,wid,wmsg,console,vals]=call(fn,nout)
% One call with its printed text captured by evalc; warnings are reported both by lastwarn and in the console.
state='returned'; eid=''; emsg=''; console=''; vals=cell(1,nout);
lastwarn('','');
try
    console=evalc('[vals{1:nout}]=fn();');
catch ME
    state='error'; eid=ME.identifier; emsg=ME.message;
end
[wmsg,wid]=lastwarn;
end

function record(files,n,state,eid,emsg,wid,wmsg,console)
fprintf(files(3),'%d\t%s\t%s\t%s\t%s\t%s\t%s\n',n,state,hextext(eid),hextext(emsg),hextext(wid),hextext(wmsg),hextext(console));
end

function put(files,n,name,v)
assert(isa(v,'double') && isreal(v) && ~issparse(v), 'case %d field %s is not a real full double', n, name);
fwrite(files(1),typecast(v(:),'uint64'),'uint64');
fprintf(files(2),'%d,%s,%d,%d,double,8\n',n,name,size(v,1),size(v,2));
end

function s=vmhwm()
% The VmHWM line of /proc/self/status (e.g. '5612340 kB'), for the job log only; '?' if it cannot be read.
s='?';
f=fopen('/proc/self/status','r');
if f<0; return; end
t=fread(f,Inf,'*char')'; fclose(f);
m=regexp(t,'VmHWM:\s*(\d+ kB)','tokens','once');
if ~isempty(m); s=m{1}; end
end

function h=hextext(s)
if isempty(s); h='-'; else; h=sprintf('%02x',unicode2native(char(s),'UTF-8')); end
end

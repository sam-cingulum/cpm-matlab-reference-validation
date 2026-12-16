function n=capture_v1453(input,out,rep)
% V1453 dim23 firstblind: one repetition of every case, genuine MATLAB built-ins only (sum, mean). Each case
% (input/cases.json) builds X from one master vector (input/p_<dist>.bin) by indexing and reshape only:
% element k (0-based, column-major) of X is master(1+mod(offset+k,M)), filled in chunks of at most 8M elements
% along the last dimension. X is rows x cols (pages 1) or rows x cols x pages for sum(X,2) and mean(X,2), and
% a x b x c for sum(X,3) and mean(X,3). Outputs r (0-based: rows of sum(X,2) on every page, or positions of
% sum(X,3)) with mod(r,zero_mod)==zero_rem are then set to -0 in every term by assignment. Then one call: sum(X,2),
% mean(X,2), sum(X,3) or mean(X,3). Output is V1427's layout: words_<rep>.bin (the binary64 words of the result,
% column-major; a rows x 1 x pages result is written as rows x pages, the same words in the same order),
% fields_<rep>.csv (case,field,rows,columns,class,word_bytes; the field is the case's class: scored, w1 or
% extrapolation) and status_<rep>.tsv (case, returned|error, error id/text, lastwarn id/text, console, all UTF-8
% hex or '-'). A returned result whose size is not the case's exact shape (rows x 1, rows x 1 x pages, or a x b)
% is recorded as an error (v1453:shape, the two sizes) and writes no words. Each case's build and call time, and
% the process's peak resident set so far (VmHWM from /proc/self/status), are printed to the job log only; neither
% reaches a record file. No forecast is read.
files=[fopen(fullfile(out,sprintf('words_%d.bin',rep)),'w','ieee-le'), ...
    fopen(fullfile(out,sprintf('fields_%d.csv',rep)),'w'), ...
    fopen(fullfile(out,sprintf('status_%d.tsv',rep)),'w')];
assert(all(files>0));
fprintf(files(2),'case,field,rows,columns,class,word_bytes\n');
fprintf(files(3),'case\tstatus\terror_id_hex\terror_text_hex\twarning_id_hex\twarning_text_hex\tconsole_hex\n');
P=struct();
for d={'fz','an','cx','az','mz'}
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
    assert(any(strcmp(q.class,{'scored','w1','extrapolation'})));
    t0=tic;
    X=build(P.(q.dist),q,negzero);
    t1=toc(t0);
    n=n+1;
    [state,eid,emsg,wid,wmsg,console,vals]=call(@() op(q.op,X),1);
    if strcmp(state,'returned') && ~isequal(size(vals{1}),expected_size(q))
        state='error'; eid='v1453:shape';
        emsg=sprintf('size [%s], not [%s]',num2str(size(vals{1})),num2str(expected_size(q)));
    end
    record(files,n,state,eid,emsg,wid,wmsg,console);
    if strcmp(state,'returned')
        assert(numel(vals{1})==q.words,'case %d returned %d words, not %d',n,numel(vals{1}),q.words);
        put(files,n,q.class,vals{1});
    end
    fprintf('V1453 rep %d case %d %s %s %s: build %.2f s, total %.2f s, VmHWM %s\n',rep,n,q.part,q.op,q.family,t1,toc(t0),vmhwm());
    clear X vals
end
for f=files; fclose(f); end
end

function X=build(v,q,negzero)
m=numel(v);
switch q.op
    case {'sum2','mean2'}
        if q.pages>1; dims=[q.rows,q.cols,q.pages]; else; dims=[q.rows,q.cols]; end
        outs=q.rows;
    case {'sum3','mean3'}; dims=[q.a,q.b,q.c]; outs=q.a*q.b;
    otherwise; error('v1453:op','unknown op %s',q.op);
end
lead=prod(dims(1:end-1));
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
    r=find(mod((0:outs-1)',q.zero_mod)==q.zero_rem);
    if any(strcmp(q.op,{'sum2','mean2'}))
        X(r,:,:)=negzero;
    else
        [i,jj]=ind2sub(dims(1:2),r);
        for p=1:numel(r); X(i(p),jj(p),:)=negzero; end
    end
end
end

function s=expected_size(q)
% The result's exact size: rows x 1 (2-D) or rows x 1 x pages (3-D) for sum(X,2) and mean(X,2); a x b for
% sum(X,3) and mean(X,3).
switch q.op
    case {'sum2','mean2'}
        if q.pages>1; s=[q.rows,1,q.pages]; else; s=[q.rows,1]; end
    case {'sum3','mean3'}; s=[q.a,q.b];
    otherwise; error('v1453:op','unknown op %s',q.op);
end
end

function y=op(name,X)
switch name
    case 'sum2'; y=sum(X,2);
    case 'mean2'; y=mean(X,2);
    case 'sum3'; y=sum(X,3);
    case 'mean3'; y=mean(X,3);
    otherwise; error('v1453:op','unknown op %s',name);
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
v=reshape(v,size(v,1),[]);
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

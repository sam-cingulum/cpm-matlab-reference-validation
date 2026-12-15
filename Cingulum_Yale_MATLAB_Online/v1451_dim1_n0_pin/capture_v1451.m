function n=capture_v1451(input,out,rep)
% V1451 dim-1 probe: one repetition of every case, genuine MATLAB built-ins only (sum, mean, nanmean). Each case
% (input/cases.json) builds its arrays from one master vector (input/p_<dist>.bin) by indexing and reshape only:
% a filled R x C array holds, at 0-based (p,r), master(1+mod(offset+p+R*r,M)), filled in chunks of at most 8M
% elements. Columns c, 0-based, with mod(c,zero_mod)==zero_rem are then set to -0 by assignment. The mask of a
% parent with R rows selects row p (0-based) when floor((p+1)*t/R)-floor(p*t/R)==1, t = mask_true. Then one call:
%   sum1      sum(X)                   X filled k x n
%   sum1d     sum(X,1)                 X filled k x n
%   gsum      sum(P(idx,:))            P filled parent_rows x n, idx = find(mask)    (kfold_cpm_withmatrix.m:70)
%   gsuml     sum(P(mask,:),1)         P and mask as gsum                            (cpm.m:32, cross.m:61)
%   xsum      sum(X)                   X = P(idx,:) built directly from the master, without a gather
%   nanmeanf  nanmean(P(mask,i)), i=1..n, one k x 1 column each                      (cpm_train.m:18)
%   ccpm      sum(sum(c .* m))         c filled parent_rows x 1, m the logical mask   (cCPM.m:131,145)
%   mean1     mean(X,1)                X filled k x n (V1451; lasso's centring, computeLambdaMax.m:46)
%   gsums     double(sum(S(idx,:)))    S = single(P), P and idx as gsum (V1451; OHBM single connectome)
% Output is V1427's layout: words_<rep>.bin (the binary64 words of the result, column-major), fields_<rep>.csv
% (case,field,rows,columns,class,word_bytes; the field is always `record_only`: V1451 scores nothing) and
% status_<rep>.tsv (case, returned|error, error id/text, lastwarn id/text, console, all UTF-8 hex or '-').
% Each case's build and call time, and the process's peak resident set so far (VmHWM from /proc/self/status,
% lead m1a277aeb2dfe64a change 6), are printed to the job log only; neither reaches a record file.
% No forecast is read.
files=[fopen(fullfile(out,sprintf('words_%d.bin',rep)),'w','ieee-le'), ...
    fopen(fullfile(out,sprintf('fields_%d.csv',rep)),'w'), ...
    fopen(fullfile(out,sprintf('status_%d.tsv',rep)),'w')];
assert(all(files>0));
fprintf(files(2),'case,field,rows,columns,class,word_bytes\n');
fprintf(files(3),'case\tstatus\terror_id_hex\terror_text_hex\twarning_id_hex\twarning_text_hex\tconsole_hex\n');
P=struct();
for d={'ka','kc'}
    f=fopen(fullfile(input,['p_',d{1},'.bin']),'r','ieee-le'); assert(f>0);
    assert(strcmp(fread(f,8,'uint8=>char')','CPMDIM11')); m=fread(f,1,'uint64');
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
    [A,mk]=build(P.(q.dist),q,negzero);
    t1=toc(t0);
    n=n+1;
    [state,eid,emsg,wid,wmsg,console,vals]=call(@() op(q,A,mk),1);
    record(files,n,state,eid,emsg,wid,wmsg,console);
    if strcmp(state,'returned')
        assert(numel(vals{1})==q.words,'case %d returned %d words, not %d',n,numel(vals{1}),q.words);
        put(files,n,'record_only',vals{1});
    end
    fprintf('V1451 rep %d case %d %s %s k=%d n=%d: build %.2f s, total %.2f s, VmHWM %s\n',rep,n,q.op,q.family,q.k,q.n,t1,toc(t0),vmhwm());
    clear A mk vals
end
for f=files; fclose(f); end
end

function [A,mk]=build(v,q,negzero)
% A is the array the call reads (X, the parent P, or cCPM's column c); mk is the mask (empty for sum1/sum1d).
mk=[];
switch q.op
    case {'sum1','sum1d'}
        A=fill(v,q.offset,q.k,q.n);
    case {'gsum','gsuml','nanmeanf'}
        A=fill(v,q.offset,q.parent_rows,q.n);
        mk=rowmask(q.parent_rows,q.mask_true);
        assert(nnz(mk)==q.k);
    case 'mean1'
        A=fill(v,q.offset,q.k,q.n);
    case 'gsums'
        A=fill(v,q.offset,q.parent_rows,q.n);
        mk=rowmask(q.parent_rows,q.mask_true);
        assert(nnz(mk)==q.k);
        A=single(A);
    case 'xsum'
        idx=find(rowmask(q.parent_rows,q.mask_true));
        assert(numel(idx)==q.k);
        m=numel(v);
        A=zeros(q.k,q.n);
        for r=1:q.n
            A(:,r)=v(1+mod(q.offset+(idx-1)+q.parent_rows*(r-1),m));
        end
    case 'ccpm'
        assert(q.n==1 && q.k==q.parent_rows);
        A=fill(v,q.offset,q.parent_rows,1);
        mk=rowmask(q.parent_rows,q.mask_true);
    otherwise
        error('v1451:op','unknown op %s',q.op);
end
if q.zero_mod>0
    assert(any(strcmp(q.op,{'sum1','sum1d'})));
    A(:,mod((0:q.n-1),q.zero_mod)==q.zero_rem)=negzero;
end
end

function X=fill(v,offset,rows,cols)
m=numel(v);
step=max(1,floor(8388608/rows));
X=zeros(rows,cols);
for s=1:step:cols
    e=min(s+step-1,cols);
    k=(s-1)*rows+(0:(e-s+1)*rows-1);
    X(:,s:e)=reshape(v(1+mod(offset+k,m)),rows,e-s+1);
end
end

function mk=rowmask(rows,t)
p=(0:rows-1)';
mk=(floor((p+1)*t/rows)-floor(p*t/rows))==1;
end

function y=op(q,A,mk)
switch q.op
    case 'sum1'; y=sum(A);
    case 'sum1d'; y=sum(A,1);
    case 'gsum'; y=sum(A(find(mk),:)); %#ok<FNDSB> the OHBM form: pos_edge = find(...)
    case 'gsuml'; y=sum(A(mk,:),1);
    case 'xsum'; y=sum(A);
    case 'nanmeanf'
        y=zeros(1,q.n);
        for i=1:q.n
            y(i)=nanmean(A(mk,i));
        end
    case 'ccpm'; y=sum(sum(A .* mk));
    case 'mean1'; y=mean(A,1);
    case 'gsums'; y=double(sum(A(find(mk),:))); %#ok<FNDSB> sum of a single is single; widened losslessly
    otherwise; error('v1451:op','unknown op %s',q.op);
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

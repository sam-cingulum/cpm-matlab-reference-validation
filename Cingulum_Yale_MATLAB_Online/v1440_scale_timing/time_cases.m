function time_cases(root,outdir,rep)
% V1440 TIMING ONLY: synthetic, unregistered, certifies nothing. Runs the job's case group (CPM_V1440_GROUP) once
% through unchanged original Yale/OHBM source and writes two files to outdir:
%   timing_<rep>.tsv   per cohort load and per call: wall seconds (tic/toc), MATLAB cputime seconds, the process's
%                      peak RSS during that piece (VmHWM after resetting it through /proc/self/clear_refs), the RSS
%                      after it, and a short detail (selected-edge widths, Kendall chunk progress, skips);
%   digests_<rep>.tsv  per returned output: MATLAB's rows, columns and class and the SHA-256 of its raw
%                      little-endian words (error and last-warning identifier and text as UTF-8 bytes). Printed text
%                      is not digested: ridgeCPM prints tic/toc times, which differ between runs.
% The clean and the probed run must write identical digests (pair_gate.py); timing files may differ.
% A soft budget (CPM_V1440_RUN_BUDGET_MIN, default 125) skips the remaining calls once a run has used it.
group=str2double(getenv('CPM_V1440_GROUP'));
assert(any(group==1:8),'CPM_V1440_GROUP must be 1-8');
budget=str2double(getenv('CPM_V1440_RUN_BUDGET_MIN'));
if isnan(budget); budget=125; end
spec=jsondecode(fileread(fullfile(root,'cases.json')));
assert(strcmp(spec.schema,'cpm-scale-v1440-cases-v1'));
cases=spec.cases; if isstruct(cases); cases=num2cell(cases); end
cases=cases(cellfun(@(c) c.group==group,cases));
assert(~isempty(cases));
input=fullfile(root,'input');
ft=fopen(fullfile(outdir,sprintf('timing_%d.tsv',rep)),'w'); assert(ft>=0);
fd=fopen(fullfile(outdir,sprintf('digests_%d.tsv',rep)),'w'); assert(fd>=0);
fprintf(ft,'case\tphase\twall_s\tcpu_s\thwm_kb\trss_kb\tdetail\n');
fprintf(fd,'case\toutput\trows\tcolumns\tclass\tsha256\n');
run_start=tic;
loaded='';A=[];B=[];m=[];
for i=1:numel(cases)
    c=cases{i};
    if toc(run_start)>budget*60
        fprintf(ft,'%s\tskipped\t0\t0\t0\t0\tsoft budget of %d min used\n',c.id,budget);
        fprintf(fd,'%s\tskipped\t0\t0\t-\t-\n',c.id);
        continue
    end
    if ~strcmp(loaded,c.cohort)
        A=[];B=[]; %#ok<NASGU>
        hwm_ok=reset_hwm(); t0=tic; c0=cputime;
        [A,B,m]=load_cohort(input,c.cohort);
        [hwm,rss]=memkb();
        fprintf(ft,'%s\tload\t%.3f\t%.3f\t%d\t%d\tcohort=%s regions=%d subjects=%d hwm_reset=%d\n', ...
            c.id,toc(t0),cputime-c0,hwm,rss,c.cohort,m.regions,m.subjects,hwm_ok);
        loaded=c.cohort;
    end
    a=parse_args(c.args);
    y=columns(B,m,c.y);
    hwm_ok=reset_hwm(); lastwarn('',''); t0=tic; c0=cputime;
    [names,vals,detail]=run_case(root,c,a,A,B,m,y,ft);
    wall=toc(t0); cpu=cputime-c0;
    [lm,lid]=lastwarn;
    [hwm,rss]=memkb();
    fprintf(ft,'%s\tcall\t%.3f\t%.3f\t%d\t%d\t%s hwm_reset=%d\n',c.id,wall,cpu,hwm,rss,detail,hwm_ok);
    names{end+1}='last_warning'; vals{end+1}=sprintf('%s\n%s',lid,lm); %#ok<AGROW>
    for q=1:numel(vals); write_digest(fd,c.id,names{q},vals{q}); end
    fprintf('%s done in %.1f s\n',c.id,wall);
end
assert(fclose(ft)==0 && fclose(fd)==0);
end

function [names,vals,detail]=run_case(root,c,a,A,~,m,y,ft)
yale=fullfile(root,'upstream','yale','matlab');
ohbm=fullfile(root,'upstream','ohbm');
names={};vals={};detail='';
seed=num(a,'seed',665);
switch c.call
    case 'cpm_main'
        d=use(fullfile(yale,'func'),{'cpm_main','cpm_check_errors','cpm_cv','cpm_train','cpm_test'});
        rng(seed,'twister'); yp=[]; pf=[]; %#ok<NASGU>
        [txt,err]=quiet(@() cpm_main(A,y,'pthresh',num(a,'pthresh'),'kfolds',num(a,'kfolds')),2); %#ok<ASGLU>
        if isempty(err); [yp,pf]=deal(txt{2}{:}); names={'y_predict','performance'}; vals={yp,pf}; end
        detail=sprintf('kfolds=%d',num(a,'kfolds'));
    case {'ohbm_kfold','ohbm_partial'}
        if strcmp(c.call,'ohbm_kfold')
            d=use(ohbm,{'kfold_cpm_withmatrix'});
            rng(seed,'twister');
            [txt,err]=quiet(@() kfold_cpm_withmatrix(A,y,num(a,'k'),num(a,'iter'),num(a,'thresh'),a.type),5);
        else
            d=use(ohbm,{'kfold_cpm_partial_withmatrix'});
            cv=columns_of(m,a.covariates);
            rng(seed,'twister');
            [txt,err]=quiet(@() kfold_cpm_partial_withmatrix(A,y,cv,num(a,'k'),num(a,'iter'),num(a,'thresh'),a.type),5);
        end
        if isempty(err)
            [ar,ap,pm,nm,pa]=deal(txt{2}{:});
            names={'all_r','all_p','pred_all','pos_mat','neg_mat'}; vals={ar,ap,pa,pm,nm};
            detail=sprintf('type=%s pos_edges=%d neg_edges=%d',a.type,nnz(triu(pm{1},1)),nnz(triu(nm{1},1)));
        end
    case 'kendall_fold'
        d=''; err=[];
        [names,vals,detail]=kendall_fold(c,a,A,y,ft);
    case {'ridge','ridge_pca'}
        lambda=[]; if ~strcmp(a.lambda,'auto'); lambda=num(a,'lambda'); end
        if strcmp(c.call,'ridge')
            d=use(fullfile(yale,'misc'),{'ridgeCPM','find_lambda','computeLambdaMax'});
            [txt,err]=quiet(@() ridgeCPM(A,y,num(a,'thresh'),num(a,'alpha'),lambda,num(a,'k'),seed),8);
            names={'q_s','q_s_fold','r_pearson','r_rank','y','beta_total','intercept_total','lambda_total'};
        else
            d=use(fullfile(yale,'misc'),{'ridgeCPM_PCA','find_lambda','computeLambdaMax'});
            [txt,err]=quiet(@() ridgeCPM_PCA(A,y,num(a,'thresh'),num(a,'alpha'),lambda,num(a,'k'),seed),10);
            names={'q_s','q_s_fold','r_pearson','r_rank','y','new_behav','pca_coef_total','coef_total','coef0_total','lambda_total'};
        end
        if isempty(err)
            vals=txt{2};
            beta=vals{strcmp(names,'beta_total')|strcmp(names,'coef_total')};
            detail=sprintf('lambda=%s selected_per_fold=%s',a.lambda,mat2str(full(sum(beta~=0,1))));
        else
            names={};
        end
    case {'oop_rcpm','oop_cross'}
        d=use(fullfile(yale,'oop'),{'cpm','rcpm','cross','predictory','group','subject','phenotype'});
        n=size(A,3);
        if strcmp(c.call,'oop_rcpm')
            g=buildgroup(A,1:n); p=phenotype("synthetic",y);
            opts=struct('control',[],'phenotype',p,'k',num(a,'k'),'thresh',num(a,'thresh'),'seed',seed);
            obj=rcpm(g,opts); clear g
        else
            n1=num(a,'n1');
            g1=buildgroup(A,1:n1); g2=buildgroup(A,n1+1:n);
            p1=phenotype("synthetic",y(1:n1)); p2=phenotype("synthetic",y(n1+1:n));
            opts=struct('control',[],'phenotype',p1,'model',string(a.model),'phenotype1',p1,'phenotype2',p2, ...
                'thresh',num(a,'thresh'));
            obj=cross(g1,g2,opts); clear g1 g2
        end
        rng(seed,'twister');
        [~,err]=quiet(@() obj.run(),0);
        if isempty(err); [~,err]=quiet(@() obj.evaluate(),0); end
        if isempty(err)
            names={'Y','coef_total','coef0_total','lambda_total','q_s','r_pearson','r_rank','mse'};
            vals={obj.Y,obj.coef_total,obj.coef0_total,obj.lambda_total,obj.q_s,obj.r_pearson,obj.r_rank,obj.mse};
            detail=sprintf('model=%s',c.call);
        end
    case 'hotelling'
        d=use(fullfile(yale,'oop','HotellingT2'),{'T2Hot2ihe'});
        n1=num(a,'n1'); X=columns_of(m,c.y); X=X(1:2*n1,:);
        [txt,err]=quiet(@() T2Hot2ihe(X,n1,n1,num(a,'alpha')),1);
        if isempty(err); names={'P'}; vals=txt{2}; end
        detail=sprintf('rows=%d width=%d',size(X,1),size(X,2));
    otherwise
        error('bad call %s',c.call);
end
if ~isempty(err)
    names={'error'}; vals={sprintf('%s\n%s',err.identifier,err.message)};
    detail=[detail ' error=' err.identifier];
end
if ~isempty(d); rmpath(d); end
end

function [names,vals,detail]=kendall_fold(c,a,A,y,ft)
% The first fold of kfold_cpm_withmatrix (CPM_OHBM 708999b, lines 20-56) with type Kendall, its corr call split into
% chunks of edge columns so progress is logged and a cap can stop it. Each column's result does not depend on the
% others. Only the first digest_chunks chunks are digested, so a capped run still compares with the other run.
k=num(a,'k'); chunk=num(a,'chunk'); cap=num(a,'cap_s'); keep=num(a,'digest_chunks');
no_nodes=size(A,1); no_sub=size(A,3);
mat=reshape(A,no_nodes*no_nodes,no_sub);
upp_id=find(triu(ones(no_nodes),1));
per_fold=round(no_sub/k);
rng(num(a,'seed'),'twister');
cur_order=randperm(no_sub);
cur_fold=cur_order(1:min(per_fold,no_sub));
train_data=mat(upp_id,:); train_data(:,cur_fold)=[];
train_score=y; train_score(cur_fold)=[];
X=train_data.'; clear train_data mat
ne=size(X,2); chunks=ceil(ne/chunk);
names={};vals={};
t_all=tic; done=0;
for j=1:chunks
    cols=(j-1)*chunk+1:min(j*chunk,ne);
    t0=tic; c0=cputime;
    [r,p]=corr(X(:,cols),train_score,'type','Kendall');
    [hwm,rss]=memkb();
    fprintf(ft,'%s\tkendall_chunk_%d\t%.3f\t%.3f\t%d\t%d\tedges=%d-%d of %d\n',c.id,j,toc(t0),cputime-c0,hwm,rss,cols(1),cols(end),ne);
    if j<=keep; names(end+1:end+2)={sprintf('r_chunk_%d',j),sprintf('p_chunk_%d',j)}; vals(end+1:end+2)={r,p}; end %#ok<AGROW>
    done=cols(end);
    if j>=keep && toc(t_all)>cap; break; end
end
detail=sprintf('train_rows=%d edges_done=%d of %d capped=%d',size(X,1),done,ne,done<ne);
end

function d=use(folder,fns)
addpath(folder);
for j=1:numel(fns)
    assert(strcmp(which(fns{j}),fullfile(folder,[fns{j} '.m'])),'%s is not the pinned upstream file',fns{j});
end
d=folder;
end

function [txt,err]=quiet(fn,nout)
% Runs fn with its printed text captured (and dropped) by evalc. txt{1} is the text, txt{2} the outputs.
err=[]; out=cell(1,nout); txt={'',out};
try
    if nout==0
        txt{1}=evalc('fn();');
    else
        txt{1}=evalc('[out{1:nout}]=fn();');
        txt{2}=out;
    end
catch e
    err=e;
end
end

function g=buildgroup(A,idx)
% V1388's helper (run_v1388.m): one subject object per column of the cohort.
subs(1,numel(idx))=subject;
for i=1:numel(idx)
    subs(i)=subject(A(:,:,idx(i),:),idx(i),"synthetic","none");
end
g=group(subs);
end

function [A,B,m]=load_cohort(input,name)
% The generator's binary64 files: edges subject-major in squareform order, rebuilt as symmetric matrices the way
% the V1391/V1394 cohorts are (lower triangle in column order, then M + M.'); behaviour column-major.
m=jsondecode(fileread(fullfile(input,[name '.json'])));
assert(strcmp(m.schema,'cpm-scale-inputs-v1'));
R=m.regions; n=m.subjects; ne=m.edges; nb=numel(m.behaviour);
fid=fopen(fullfile(input,m.files.edges.name),'r','ieee-le'); assert(fid>=0);
E=fread(fid,[ne n],'*double'); fclose(fid);
assert(isequal(size(E),[ne n]));
A=zeros(R,R,n); L=tril(true(R),-1);
for s=1:n
    M=zeros(R); M(L)=E(:,s); A(:,:,s)=M+M.';
end
clear E
fid=fopen(fullfile(input,m.files.behav.name),'r','ieee-le'); assert(fid>=0);
B=fread(fid,[n nb],'*double'); fclose(fid);
assert(isequal(size(B),[n nb]));
m.B=B;
end

function y=columns(B,m,spec)
names=strsplit(spec,',');
idx=cellfun(@(s) find(strcmp(m.behaviour,s)),names);
y=B(:,idx);
end

function x=columns_of(m,spec)
x=columns(m.B,m,spec);
end

function a=parse_args(spec)
a=struct();
for t=strsplit(spec,';')
    kv=strsplit(t{1},'='); assert(numel(kv)==2,'bad argument %s',t{1});
    a.(kv{1})=kv{2};
end
end

function v=num(a,key,default)
if ~isfield(a,key); v=default; return; end
v=str2double(a.(key)); assert(~isnan(v),'%s is not a number',key);
end

function ok=reset_hwm()
ok=0;
fid=fopen('/proc/self/clear_refs','w');
if fid>=0
    ok=fprintf(fid,'5')==1; ok=(fclose(fid)==0)&&ok;
end
end

function [hwm,rss]=memkb()
t=fileread('/proc/self/status');
hwm=str2double(regexp(t,'VmHWM:\s*(\d+)','tokens','once'));
rss=str2double(regexp(t,'VmRSS:\s*(\d+)','tokens','once'));
end

function write_digest(fd,id,name,v)
if iscell(v)
    fprintf(fd,'%s\t%s\t%d\t%d\tcell\t-\n',id,name,size(v,1),size(v,2));
    for q=1:numel(v); write_digest(fd,id,sprintf('%s{%d}',name,q),v{q}); end
    return
end
if isstruct(v)
    f=sort(fieldnames(v));
    fprintf(fd,'%s\t%s\t%d\t%d\tstruct\t-\n',id,name,size(v,1),size(v,2));
    for q=1:numel(f); write_digest(fd,id,[name '.' f{q}],[v.(f{q})]); end
    return
end
if ischar(v) || isstring(v)
    bytes=unicode2native(char(v),'UTF-8');
elseif islogical(v)
    bytes=uint8(v(:)).';
else
    bytes=typecast(double(full(v(:))).','uint8');
end
md=java.security.MessageDigest.getInstance('SHA-256');
if ~isempty(bytes); md.update(typecast(uint8(bytes),'int8')); end
h=sprintf('%02x',typecast(md.digest(),'uint8'));
fprintf(fd,'%s\t%s\t%d\t%d\t%s\t%s\n',id,name,size(v,1),size(v,2),class(v),h);
end

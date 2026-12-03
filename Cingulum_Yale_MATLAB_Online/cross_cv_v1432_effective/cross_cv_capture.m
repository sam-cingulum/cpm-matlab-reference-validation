function rows=cross_cv_capture(cases,mode)
% Both clean and probed entrypoints execute these identical bytes.
rows=cell(1,numel(cases));
for j=1:numel(cases)
    q=cases(j); n=q.n; m=numel(q.x)/n;
    assert(startsWith(q.id,[mode,'-']) && m==fix(m));
    X=reshape(hex2num(char(q.x)),n,m); y=hex2num(char(q.y));
    args={'Alpha',q.alpha}; if q.default_alpha; assert(q.alpha==1); args={}; end
    rng(q.seed,'twister'); lastwarn('','');
    txt=evalc('[b,fit]=lasso(X,y,args{:},''CV'',10);');
    wa=warn_record(txt); next=rand(1,4);
    rng(q.seed,'twister'); lastwarn('','');
    txt=evalc('part=cvpartition(n,''KFold'',10);');
    wp=warn_record(txt); afterpart=rand(1,4);
    rng(q.seed,'twister'); p=cvpartition(n,'KFold',10); lastwarn('','');
    b2=[]; explicit_fit=struct(); % Bind evalc outputs in the function workspace before use.
    txt=evalc('[b2,explicit_fit]=lasso(X,y,args{:},''CV'',p);');
    we=warn_record(txt); next2=rand(1,4);
    lastwarn('',''); txt=evalc('[b3,nocv]=lasso(X,y,args{:});'); wn=warn_record(txt);
    labels=zeros(n,1); loss=zeros(10,numel(fit.Lambda)); sizes=zeros(10,1);
    folds=cell(1,10);
    for k=1:10
        tr=training(part,k); testidx=test(part,k); labels(testidx)=k; sizes(k)=sum(testidx);
        lastwarn('','');
        txt=evalc('[c,f]=lasso(X(tr,:),y(tr),args{:},''Lambda'',fit.Lambda);');
        wf=warn_record(txt);
        assert(isequal(f.Lambda,fit.Lambda));
        direct=X(testidx,:)*c+f.Intercept;
        loss(k,:)=mean((direct-y(testidx)).^2,1);
        % Diagnostic reproduces the decreasing penalty layout used by the internal CV product.
        rev=X(testidx,:)*c(:,end:-1:1)+f.Intercept(end:-1:1);
        sq=(y(testidx)-rev).^2;
        weights=ones(sizes(k),1)/sizes(k);
        wl=(weights.'*sq)/sum(weights);
        folds{k}=struct('fold',k,'held',find(testidx).','fit',fit_trace(c,f), ...
            'prediction',{bits(rev(:,end:-1:1))},'squared_error',{bits(sq(:,end:-1:1))}, ...
            'weighted_loss',{bits(wl(end:-1:1))},'direct_prediction',{bits(direct)},'warning',wf);
    end
    rows{j}=struct('id',q.id,'status','returned','lambda',{bits(fit.Lambda)},'labels',{bits(labels)}, ...
        'next',{bits(next)},'next_explicit',{bits(next2)},'next_partition',{bits(afterpart)}, ...
        'actual',summary(b,fit),'explicit',summary(b2,explicit_fit),'nocv_b',{bits(b3)}, ...
        'nocv_lambda',{bits(nocv.Lambda)},'nocv_ic',{bits(nocv.Intercept)}, ...
        'full_trace',fit_trace(b3,nocv),'fold_trace',{folds},'loss',{bits(loss)},'sizes',{bits(sizes)}, ...
        'warnings',struct('actual',wa,'partition',wp,'explicit',we,'nocv',wn));
end
end
function s=summary(b,fit)
s=struct('b',{bits(b)},'ic',{bits(fit.Intercept)},'mse',{bits(fit.MSE)},'se',{bits(fit.SE)}, ...
    'lambda',{bits(fit.Lambda)},'idx_min',fit.IndexMinMSE,'idx_1se',fit.Index1SE,'shape',size(b));
end
function s=fit_trace(b,fit)
s=struct('b',{bits(b)},'ic',{bits(fit.Intercept)},'lambda',{bits(fit.Lambda)},'training_mse',{bits(fit.MSE)});
end
function b=bits(x)
assert(isa(x,'double') && isreal(x));
b=cellstr(num2hex(x(:)));
end
function w=warn_record(txt)
[msg,id]=lastwarn;
w=struct('id',id,'text',msg,'console',txt);
end

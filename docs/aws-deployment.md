# AWS Deployment Guide (Phase 9)

Nothing in this guide has been run yet. No AWS resources exist. Every step that creates something that can cost money is marked **PAID** and is only done after you approve it.

## 1. Architecture

```
GitHub push to main
   |
   v
GitHub Actions: test -> docker build + smoke test -> deploy
   |  (OIDC: short-lived credentials, no stored AWS keys)
   |-- docker push --> Amazon ECR (private image registry)
   '-- SSM Run Command --> EC2 instance (t3.small, Amazon Linux 2023)
                              |  k3s (single-node Kubernetes)
                              |  Deployment (1 Pod) + PVC (local-path on the EBS disk)
                              '  Service NodePort 30080
You  --- SSM port-forward tunnel (your AWS login) ---> localhost:8082
```

Region: `eu-north-1` (Stockholm). All resources are tagged `Project=internship-tracker`.

## 2. Estimated cost (pricing checked, verify before you start)

| Item | Estimate per month | Source |
|------|-------------------|--------|
| EC2 `t3.small` (2 vCPU, 2 GB): $0.0216/hour x 730 | $15.77 | AWS Price List API, `eu-north-1`, Linux, checked through the CLI |
| Public IPv4 address: $0.005/hour x 730 | $3.65 | AWS Price List API |
| EBS gp3 disk, 20 GB x $0.0836 | $1.67 | AWS Price List API |
| ECR storage, $0.10 per GB-month, under 1 GB | under $0.10 | AWS Price List API |
| Data transfer out: first 100 GB per month is free | about $0 | [AWS blog](https://aws.amazon.com/blogs/aws/free-data-transfer-out-to-internet-when-moving-out-of-aws/) |
| SSM, IAM, OIDC, AWS Budgets (basic) | $0 | [AWS Budgets pricing](https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/) |
| **Total** | **about $21.2 before tax, about $26.5 with 25% VAT** | |

Swedish VAT of 25% may be added: about $27. At roughly 9.5-10 SEK per USD (check today's rate) that is about 260-270 SEK, which is inside your 300 SEK target but without much margin. Reduce the risk by deleting everything on day 30, and by making sure no second instance, extra volume or Elastic IP exists.

`t3.micro` (1 GB) would cost less but is too small for k3s plus the app, so it is not recommended.

### Free plan (your account)
Your account is on the **Free plan** with $100 in credits and 182 days remaining. You can earn up to $100 more by trying services. The plan cannot charge you: it ends after 6 months or when credits run out, whichever comes first, and then the account closes (90 days to upgrade). So the roughly $22-27 for one month should be paid from credits, not from your card ([AWS: Choosing a plan](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html)). The 300 SEK limit stays as a second safety net.

**Supported on your plan** (from [AWS: services in the new experience](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html)): EC2 (`t3.small` is Free plan eligible, [source](https://aws.amazon.com/free/compute/)), EBS, ECR, VPC, IAM, STS, Systems Manager, CloudWatch, Budgets, Cost Explorer, Resource Groups, Service Quotas. **Not available:** IAM Identity Center and Organizations. **Restrictions to know about:** only your assigned Region (`eu-north-1`) works, and cross-Region features are not supported. A point to confirm by trying it: whether IAM allows creating the GitHub OIDC provider. Nothing in the published Free plan policies blocks it, and it is free to test.

Keep the account on the Free plan. Upgrading is not needed for this project. Do not join AWS Organizations or Control Tower, which would upgrade the account automatically.

## 3. How you access the app (decision)

The app has **no login**. Anyone who can reach it can read, change and delete all data, and can use the job-URL fetcher from our server. So it is not put on the open internet.

| Option | Security | Effort | Verdict |
|--------|----------|--------|---------|
| **A. Private: SSM port-forward tunnel** (recommended) | The security group has zero inbound rules. Only you, logged in to AWS, can open a tunnel to `http://localhost:8082`. Encrypted by AWS. | Install AWS CLI and the Session Manager plugin | Chosen |
| B. Public HTTP on port 80 | Anyone can use and delete data. Traffic is not encrypted. | Easy | Not recommended |
| C. Public HTTPS with a free hostname such as `<ip>.sslip.io` plus Caddy for the certificate and a password | Safe if a password is set | Adds a component (Caddy) and auth | Optional later, only with a password |

Consequence: there is no public link to share. For your portfolio, add screenshots and a short screen recording to the README. This changes requirement NFR-7 from "public URL" to "hosted on AWS, reachable through a secure tunnel". The CV claim "AWS for cloud hosting" stays true.

## 4. Security measures

| Risk | Measure |
|------|---------|
| SSRF to internal addresses | Code: only public IP addresses, every redirect re-checked (Phase 5b). |
| DNS rebinding | **Fixed in code:** the app resolves the hostname once, checks the address, and then connects to that exact address. No second lookup happens. Tested. |
| Reading AWS credentials from the metadata service (169.254.169.254) | IMDSv2 required and hop limit 1. Containers are one network hop further away, so they cannot reach it. The app also refuses that address. |
| Stolen access keys | None exist. GitHub uses OIDC, the instance uses an IAM role, you use SSO. |
| Over-powerful CI | The GitHub role can only push to one ECR repository, and run one command document on one instance. It can only be assumed from the `main` branch of this repository. |
| Open ports | None. Management and access go through SSM. No SSH key, no port 22. |
| Unencrypted disk | EBS volume encrypted. |
| Runaway cost | Budget alerts, one small instance, lifecycle rule keeping 5 images, teardown plan. |

Remaining limits, accepted for a student project: no authentication in the app, single instance and single node (no high availability), no backups (data is on the instance disk and is deleted with it), and `curl | sh` is used to install k3s from its official site (pinned version).

## 5. Part A: Account, billing alerts and budget (free)

Your account uses AWS's "new experience" with the **Free plan**. Some screens differ from older guides (for example there is no *Billing preferences* page, and IAM Identity Center is not available on this plan). Everything below works on the Free plan.

1. **MFA:** turn on MFA for your sign-in (done). Never create long-lived access keys.
2. **Budgets:** a monthly cost budget of $25 with alerts at 85% actual, 100% actual and 100% forecasted, plus a separate zero-spend budget (done). Budgets are free.
3. **Check your Region:** open <https://settings.aws.com> > **Project** > **Additional info**. On the new experience AWS fixes the Region from your contact address, and it must show **Europe (Stockholm) `eu-north-1`**. We only ever use that Region.
4. **Install the CLI** (version 2.32.0 or newer is required for `aws login`):
   ```
   brew install awscli
   brew install --cask session-manager-plugin
   aws --version
   ```
5. **Sign in from the terminal with your console login** (temporary credentials, no access keys, valid up to 12 hours and refreshed automatically):
   ```
   aws login --profile tracker
   ```
   A browser opens. Sign in as usual and approve. If asked for a default Region, enter `eu-north-1`. Then, in every terminal you use:
   ```
   export AWS_PROFILE=tracker AWS_REGION=eu-north-1
   aws sts get-caller-identity       # shows your account id
   ```
   To end a session: `aws logout --profile tracker`. When the 12 hours expire, run `aws login --profile tracker` again.
   *If `aws login` does not work for your account type*, tell me the exact error. Fallbacks that avoid IAM Identity Center: an IAM user with the `SignInLocalDevelopmentAccess` policy, or AWS CloudShell in the browser for everything except the SSM tunnel.

### Preflight checks (read-only, free)
Run these before Part B. They confirm the Free plan allows what we need.
```
aws ec2 describe-vpcs --filters Name=isDefault,Values=true --query 'Vpcs[].VpcId'        # a default VPC must exist
aws service-quotas get-service-quota --service-code ec2 --quota-code L-1216C47A --query 'Quota.Value'   # must be 2 or more (t3.small has 2 vCPUs)
aws ecr describe-repositories                                                            # empty list = ECR works
aws iam list-roles --query 'Roles[].RoleName'                                            # IAM works
aws ssm describe-instance-information                                                    # empty list = SSM works
```
If the vCPU quota is 1, `t3.small` cannot start. In that case we request an increase in **Service Quotas** (free) or stop and rethink before spending anything.

## 6. Part B: Create the resources (PAID: needs your approval first)

Set these once per terminal. `ACCOUNT_ID` comes from `get-caller-identity`.
```
export ACCOUNT_ID=123456789012
export TAG='Key=Project,Value=internship-tracker'
```

**B1. ECR repository** (pennies)
```
aws ecr create-repository --repository-name internship-tracker \
  --image-scanning-configuration scanOnPush=true --tags $TAG
aws ecr put-lifecycle-policy --repository-name internship-tracker --lifecycle-policy-text \
 '{"rules":[{"rulePriority":1,"description":"keep last 5","selection":{"tagStatus":"any","countType":"imageCountMoreThan","countNumber":5},"action":{"type":"expire"}}]}'
```

**B2. IAM role for the instance** (free)
```
sed -i '' "s/ACCOUNT_ID/$ACCOUNT_ID/" deploy/iam/ec2-ecr-pull-policy.json
aws iam create-role --role-name tracker-ec2-role --assume-role-policy-document file://deploy/iam/ec2-trust.json --tags $TAG
aws iam attach-role-policy --role-name tracker-ec2-role --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam put-role-policy --role-name tracker-ec2-role --policy-name ecr-pull --policy-document file://deploy/iam/ec2-ecr-pull-policy.json
aws iam create-instance-profile --instance-profile-name tracker-ec2-profile
aws iam add-role-to-instance-profile --instance-profile-name tracker-ec2-profile --role-name tracker-ec2-role
```

**B3. Security group with no inbound rules** (free)
```
VPC_ID=$(aws ec2 describe-vpcs --filters Name=isDefault,Values=true --query 'Vpcs[0].VpcId' --output text)
SG_ID=$(aws ec2 create-security-group --group-name tracker-sg --description "no inbound" --vpc-id $VPC_ID \
  --tag-specifications "ResourceType=security-group,Tags=[{$TAG}]" --query GroupId --output text)
echo $SG_ID
```
A new security group allows all outbound traffic and no inbound traffic. Do not add rules.

**B4. The instance (PAID: about $0.03/hour all-in, about $22/month)**
```
SUBNET_ID=$(aws ec2 describe-subnets --filters Name=default-for-az,Values=true Name=availability-zone,Values=eu-north-1a --query 'Subnets[0].SubnetId' --output text)
AMI_ID=$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 --query Parameter.Value --output text)
aws ec2 run-instances --image-id $AMI_ID --instance-type t3.small --iam-instance-profile Name=tracker-ec2-profile \
  --network-interfaces "DeviceIndex=0,SubnetId=$SUBNET_ID,AssociatePublicIpAddress=true,Groups=$SG_ID" \
  --metadata-options HttpTokens=required,HttpPutResponseHopLimit=1,HttpEndpoint=enabled \
  --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=20,VolumeType=gp3,Encrypted=true,DeleteOnTermination=true}' \
  --user-data file://deploy/user-data.sh \
  --tag-specifications "ResourceType=instance,Tags=[{$TAG},{Key=Name,Value=internship-tracker}]" "ResourceType=volume,Tags=[{$TAG}]" \
  --query 'Instances[0].InstanceId' --output text
```
Save the instance id. After about 3 minutes it should appear as managed: `aws ssm describe-instance-information --query 'InstanceInformationList[].[InstanceId,PingStatus]'` (expect `Online`). Check that k3s is up with the `aws ssm send-command` or the SSM session in Part D.

## 7. Part C: Continuous deployment with GitHub Actions

**C1. Let GitHub sign in to AWS** (free)
```
aws iam create-open-id-connect-provider --url https://token.actions.githubusercontent.com --client-id-list sts.amazonaws.com
sed -i '' "s/ACCOUNT_ID/$ACCOUNT_ID/" deploy/iam/github-trust.json deploy/iam/github-deploy-policy.json
sed -i '' "s/INSTANCE_ID/i-xxxxxxxxxxxxxxxxx/" deploy/iam/github-deploy-policy.json     # your instance id
aws iam create-role --role-name tracker-github-deploy --assume-role-policy-document file://deploy/iam/github-trust.json --tags $TAG
aws iam put-role-policy --role-name tracker-github-deploy --policy-name deploy --policy-document file://deploy/iam/github-deploy-policy.json
```
GitHub's newer default OIDC subject contains the numeric owner and repository ids (`repo:OWNER@OWNER_ID/REPO@REPO_ID:ref:refs/heads/main`), which cannot be spoofed by a renamed or recreated repository. The trust file already contains this repository's values. For another repository, read yours with `gh api repos/OWNER/REPO/actions/oidc/customization/sub` (field `sub_claim_prefix`).

Do not commit the edited JSON files with your account id. Run `git checkout deploy/iam` afterwards, or keep the changes uncommitted. (Account ids are not secret, but it is tidier.)

**C2. Tell the workflow what to use** (repository variables, not secrets: none of these values is sensitive)
```
gh variable set AWS_REGION --body eu-north-1
gh variable set ECR_REPOSITORY --body internship-tracker
gh variable set EC2_INSTANCE_ID --body i-xxxxxxxxxxxxxxxxx
gh variable set AWS_ROLE_ARN --body arn:aws:iam::${ACCOUNT_ID}:role/tracker-github-deploy
gh variable set AWS_DEPLOY_ENABLED --body true      # the switch: turns the deploy job on
```

**C3. Deploy:** push any commit to `main`, then run `gh run watch`. The `deploy` job builds and pushes the image tagged with the commit SHA, then asks the instance to deploy it through SSM.

## 8. Part D: Open and verify the app

```
aws ssm start-session --target i-xxxxxxxxxxxxxxxxx \
  --document-name AWS-StartPortForwardingSession \
  --parameters '{"portNumber":["30080"],"localPortNumber":["8082"]}'
```
Open http://localhost:8082. Stop the tunnel with Ctrl+C. Verify:
- App loads, you can add, edit and delete applications.
- `aws ssm send-command` or a session shows `kubectl get pods` running (use `sudo k3s kubectl get pods`).
- Persistence: delete the Pod (`sudo k3s kubectl delete pod -l app=internship-tracker`) or reboot the instance, then confirm the data is still there.
- No public access: from a different network, `curl http://<public-ip>:30080` must time out.
- Job-URL fetch works on an Aqua Dental or Jobbsafari job page.

## 9. Part E: Remove everything after one month

Do this in order. Terminating stops the EC2 and public IP charges. A **stopped** instance still pays for its disk, so always terminate.

```
# 0. stop automatic deploys
gh variable set AWS_DEPLOY_ENABLED --body false

# 1. instance (this also deletes its disk and releases the public IP)
aws ec2 terminate-instances --instance-ids i-xxxxxxxxxxxxxxxxx
aws ec2 wait instance-terminated --instance-ids i-xxxxxxxxxxxxxxxxx

# 2. security group
aws ec2 delete-security-group --group-id $SG_ID

# 3. image registry (deletes all images)
aws ecr delete-repository --repository-name internship-tracker --force

# 4. IAM
aws iam remove-role-from-instance-profile --instance-profile-name tracker-ec2-profile --role-name tracker-ec2-role
aws iam delete-instance-profile --instance-profile-name tracker-ec2-profile
aws iam detach-role-policy --role-name tracker-ec2-role --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam delete-role-policy --role-name tracker-ec2-role --policy-name ecr-pull
aws iam delete-role --role-name tracker-ec2-role
aws iam delete-role-policy --role-name tracker-github-deploy --policy-name deploy
aws iam delete-role --role-name tracker-github-deploy
aws iam delete-open-id-connect-provider --open-id-connect-provider-arn arn:aws:iam::${ACCOUNT_ID}:oidc-provider/token.actions.githubusercontent.com
```
Then **verify that nothing chargeable is left:**
```
aws ec2 describe-instances --query 'Reservations[].Instances[?State.Name!=`terminated`].[InstanceId,State.Name]'
aws ec2 describe-volumes --query 'Volumes[].[VolumeId,State]'
aws ec2 describe-snapshots --owner-ids self --query 'Snapshots[].SnapshotId'
aws ec2 describe-addresses
aws ecr describe-repositories
```
All should be empty. Also open **Resource Groups > Tag Editor**, search all regions for the tag `Project=internship-tracker`. Check **Billing > Bills** again after 1-2 days. Keep the budget (it is free) so you are warned if anything unexpected appears. Optionally close the AWS account under **Account settings** if you do not plan to use it again (you can reopen within 90 days; Free plan accounts close automatically).

After teardown, the README should say the live demo is no longer running and point to screenshots.

## 10. Rollback and troubleshooting
- Failed deploy: the `deploy` job shows the instance output. Previous Pod stays until the new rollout is applied (`Recreate` strategy means a short downtime during a deploy).
- Redeploy an older version: re-run the workflow for an older commit, or use `git revert`.
- Cannot start a tunnel: check that `session-manager-plugin` is installed and the instance shows `Online` in SSM.
- Image pull errors: run `deploy/deploy.sh` again, which refreshes the ECR login (it expires after 12 hours).

#!/usr/bin/env python3
"""
AWS Infrastructure Diagram Generator
Generates a visual diagram of AWS infrastructure using the specified AWS profile.
"""

import boto3
from diagrams import Diagram, Cluster, Edge
from diagrams.aws.compute import EC2, ECS
from diagrams.aws.database import RDS, Dynamodb
from diagrams.aws.network import VPC, ALB, CloudFront, NATGateway
from diagrams.aws.storage import S3
from diagrams.onprem.client import User
import sys
from typing import List, Dict, Optional, Tuple


class AWSInfraDiagram:
    def __init__(self, profile_name: str = "devops-hamza"):
        """Initialize with AWS profile name."""
        self.profile_name = profile_name
        self.session = boto3.Session(profile_name=profile_name)
        self.region = self.session.region_name or "us-east-1"
        self.resources = {}

    def discover_resources(self):
        """Discover AWS resources across different services."""
        print(f"Discovering AWS resources in profile '{self.profile_name}' (region: {self.region})...")
        
        # EC2 Instances - Filter for nextjs and medusa
        try:
            ec2 = self.session.client('ec2')
            instances = ec2.describe_instances()
            all_instances = [
                inst for res in instances.get('Reservations', [])
                for inst in res.get('Instances', [])
                if inst['State']['Name'] != 'terminated'
            ]
            
            # Filter instances by name or tags containing "nextjs", "medusa", or "pimcore"
            filtered_instances = []
            pimcore_instances = []
            medusa_instances = []
            for inst in all_instances:
                instance_name = ""
                # Get instance name from tags
                if inst.get('Tags'):
                    for tag in inst['Tags']:
                        if tag.get('Key') == 'Name':
                            instance_name = tag.get('Value', '').lower()
                            break
                
                # Check if instance is Pimcore
                if 'pimcore' in instance_name:
                    pimcore_instances.append(inst)
                    filtered_instances.append(inst)
                    continue
                
                # Check if instance is Medusa
                if 'medusa' in instance_name:
                    medusa_instances.append(inst)
                    filtered_instances.append(inst)
                    continue
                
                # Check if instance name or tags contain "nextjs"
                if 'nextjs' in instance_name:
                    filtered_instances.append(inst)
                    continue
                
                # Also check all tags for these keywords
                if inst.get('Tags'):
                    for tag in inst['Tags']:
                        tag_value = tag.get('Value', '').lower()
                        if 'pimcore' in tag_value:
                            pimcore_instances.append(inst)
                            filtered_instances.append(inst)
                            break
                        elif 'medusa' in tag_value:
                            medusa_instances.append(inst)
                            filtered_instances.append(inst)
                            break
                        elif 'nextjs' in tag_value:
                            filtered_instances.append(inst)
                            break
            
            self.resources['ec2'] = filtered_instances
            self.resources['pimcore_instances'] = pimcore_instances
            self.resources['medusa_instances'] = medusa_instances
            print(f"  Found {len(all_instances)} total EC2 instances")
            print(f"  Filtered to {len(self.resources['ec2'])} nextjs/medusa/pimcore instances")
            if pimcore_instances:
                print(f"  Including {len(pimcore_instances)} Pimcore instances")
            if medusa_instances:
                print(f"  Including {len(medusa_instances)} Medusa instances")
            
            # Get subnet information for filtered instances
            if self.resources['ec2']:
                subnet_ids = list(set([inst.get('SubnetId') for inst in self.resources['ec2'] if inst.get('SubnetId')]))
                if subnet_ids:
                    subnets = ec2.describe_subnets(SubnetIds=subnet_ids)
                    self.resources['subnets'] = subnets.get('Subnets', [])
                    
                    # Get route tables to determine public/private subnets
                    route_tables = ec2.describe_route_tables()
                    self.resources['route_tables'] = route_tables.get('RouteTables', [])
                    
                    # Get internet gateways
                    igws = ec2.describe_internet_gateways()
                    igw_ids = [igw['InternetGatewayId'] for igw in igws.get('InternetGateways', [])]
                    
                    # Determine which subnets are public (have route to IGW)
                    public_subnet_ids = set()
                    for rt in self.resources['route_tables']:
                        for route in rt.get('Routes', []):
                            if route.get('GatewayId') in igw_ids:
                                # This route table has IGW, so associated subnets are public
                                for assoc in rt.get('Associations', []):
                                    if assoc.get('SubnetId'):
                                        public_subnet_ids.add(assoc['SubnetId'])
                    
                    # Mark subnets as public or private
                    for subnet in self.resources['subnets']:
                        subnet['IsPublic'] = subnet['SubnetId'] in public_subnet_ids
                    
                    # Discover NAT Gateways
                    nat_gateways = ec2.describe_nat_gateways()
                    self.resources['nat_gateways'] = [
                        ngw for ngw in nat_gateways.get('NatGateways', [])
                        if ngw.get('State') == 'available'
                    ]
                    
                    # Map NAT Gateways to subnets (which subnets route through NAT)
                    nat_subnet_mapping = {}  # subnet_id -> nat_gateway_id
                    for rt in self.resources['route_tables']:
                        for route in rt.get('Routes', []):
                            nat_gw_id = route.get('NatGatewayId')
                            if nat_gw_id:
                                # This route table has NAT Gateway route
                                for assoc in rt.get('Associations', []):
                                    if assoc.get('SubnetId'):
                                        nat_subnet_mapping[assoc['SubnetId']] = nat_gw_id
                    
                    # Store NAT Gateway mapping in subnet info
                    for subnet in self.resources['subnets']:
                        subnet['NatGatewayId'] = nat_subnet_mapping.get(subnet['SubnetId'])
                    
                    # Get VPC information for subnets
                    vpc_ids = list(set([subnet.get('VpcId') for subnet in self.resources['subnets'] if subnet.get('VpcId')]))
                    if vpc_ids:
                        vpcs = ec2.describe_vpcs(VpcIds=vpc_ids)
                        self.resources['vpcs'] = vpcs.get('Vpcs', [])
                        # Create VPC dict for quick lookup
                        vpc_dict = {vpc['VpcId']: vpc for vpc in self.resources['vpcs']}
                        # Add VPC info to subnets
                        for subnet in self.resources['subnets']:
                            vpc_id = subnet.get('VpcId')
                            if vpc_id in vpc_dict:
                                subnet['VpcInfo'] = vpc_dict[vpc_id]
                    
                    print(f"  Found {len(self.resources['subnets'])} subnets")
                    print(f"  Found {len(self.resources.get('vpcs', []))} VPCs")
                    print(f"  Public subnets: {len([s for s in self.resources['subnets'] if s.get('IsPublic')])}")
                    print(f"  Private subnets: {len([s for s in self.resources['subnets'] if not s.get('IsPublic')])}")
                    print(f"  Found {len(self.resources['nat_gateways'])} NAT Gateways")
                    nat_using_subnets = len([s for s in self.resources['subnets'] if s.get('NatGatewayId')])
                    print(f"  Subnets using NAT Gateway: {nat_using_subnets}")
        except Exception as e:
            print(f"  Error discovering EC2: {e}")
            self.resources['ec2'] = []
            self.resources['subnets'] = []

        # RDS Databases
        try:
            rds = self.session.client('rds')
            db_instances = rds.describe_db_instances()
            self.resources['rds'] = db_instances.get('DBInstances', [])
            
            # Get RDS subnet groups to map RDS to VPCs
            if self.resources['rds']:
                ec2 = self.session.client('ec2')
                for db_instance in self.resources['rds']:
                    db_subnet_group_name = db_instance.get('DBSubnetGroup', {}).get('DBSubnetGroupName')
                    if db_subnet_group_name:
                        try:
                            subnet_groups = rds.describe_db_subnet_groups(DBSubnetGroupName=db_subnet_group_name)
                            if subnet_groups.get('DBSubnetGroups'):
                                subnet_group = subnet_groups['DBSubnetGroups'][0]
                                # Get VPC ID from subnet group
                                vpc_id = subnet_group.get('VpcId')
                                db_instance['VpcId'] = vpc_id
                                
                                # Get subnet IDs from subnet group
                                subnet_ids = [subnet.get('SubnetIdentifier') for subnet in subnet_group.get('Subnets', [])]
                                db_instance['SubnetIds'] = subnet_ids
                        except Exception as e:
                            print(f"    Warning: Could not get subnet group info for RDS {db_instance.get('DBInstanceIdentifier')}: {e}")
            
            print(f"  Found {len(self.resources['rds'])} RDS instances")
        except Exception as e:
            print(f"  Error discovering RDS: {e}")
            self.resources['rds'] = []

        # Skip S3 buckets
            self.resources['s3'] = []

        # Load Balancers (ALB/NLB)
        try:
            elbv2 = self.session.client('elbv2')
            load_balancers = elbv2.describe_load_balancers()
            self.resources['alb'] = load_balancers.get('LoadBalancers', [])
            print(f"  Found {len(self.resources['alb'])} Load Balancers")
        except Exception as e:
            print(f"  Error discovering Load Balancers: {e}")
            self.resources['alb'] = []

        # CloudFront distributions (to find S3 origins)
        try:
            cf = self.session.client('cloudfront')
            dists = cf.list_distributions()
            cf_items = dists.get('DistributionList', {}).get('Items', [])
            self.resources['cloudfront'] = cf_items
            s3_buckets = set()
            for dist in cf_items:
                origins = dist.get('Origins', {}).get('Items', [])
                for origin in origins:
                    domain = origin.get('DomainName', '')
                    # domain like bucket.s3.amazonaws.com or bucket.s3.<region>.amazonaws.com
                    if '.s3' in domain:
                        bucket = domain.split('.s3')[0]
                        s3_buckets.add(bucket)
            self.resources['cf_s3_buckets'] = list(s3_buckets)
            print(f"  Found {len(cf_items)} CloudFront distributions, S3 origins: {len(s3_buckets)}")
        except Exception as e:
            print(f"  Error discovering CloudFront: {e}")
            self.resources['cloudfront'] = []
            self.resources['cf_s3_buckets'] = []

        # VPCs
        try:
            ec2 = self.session.client('ec2')
            vpcs = ec2.describe_vpcs()
            self.resources['vpc'] = vpcs.get('Vpcs', [])
            print(f"  Found {len(self.resources['vpc'])} VPCs")
        except Exception as e:
            print(f"  Error discovering VPCs: {e}")
            self.resources['vpc'] = []

        # Skip Lambda functions
            self.resources['lambda'] = []

        # ECS Clusters
        try:
            ecs = self.session.client('ecs')
            clusters = ecs.list_clusters()
            if clusters.get('clusterArns'):
                cluster_details = ecs.describe_clusters(clusters=clusters['clusterArns'])
                self.resources['ecs'] = cluster_details.get('clusters', [])
                print(f"  Found {len(self.resources['ecs'])} ECS clusters")
            else:
                self.resources['ecs'] = []
        except Exception as e:
            print(f"  Error discovering ECS: {e}")
            self.resources['ecs'] = []

        # Skip CI/CD
            self.resources['codepipeline'] = []
            self.resources['codebuild'] = []

        # DynamoDB Tables
        try:
            dynamodb = self.session.client('dynamodb')
            tables = dynamodb.list_tables()
            if tables.get('TableNames'):
                self.resources['dynamodb'] = tables['TableNames']
                print(f"  Found {len(self.resources['dynamodb'])} DynamoDB tables")
            else:
                self.resources['dynamodb'] = []
        except Exception as e:
            print(f"  Error discovering DynamoDB: {e}")
            self.resources['dynamodb'] = []

        print(f"\nDiscovery complete!")

    def get_instance_name(self, instance: Dict) -> str:
        """Get instance name from tags."""
        if instance.get('Tags'):
            for tag in instance['Tags']:
                if tag.get('Key') == 'Name':
                    return tag.get('Value', '')
        return f"EC2-{instance.get('InstanceId', 'unknown')[:8]}"
    
    def get_subnet_name(self, subnet: Dict) -> str:
        """Get subnet name from tags."""
        if subnet.get('Tags'):
            for tag in subnet['Tags']:
                if tag.get('Key') == 'Name':
                    return tag.get('Value', '')
        return subnet.get('SubnetId', 'unknown')[:12]
    
    def get_vpc_name(self, vpc: Dict) -> str:
        """Get VPC name from tags."""
        if vpc.get('Tags'):
            for tag in vpc['Tags']:
                if tag.get('Key') == 'Name':
                    return tag.get('Value', '')
        return vpc.get('VpcId', 'unknown')[:12]

    def generate_diagram(self, output_file: str = "aws_infrastructure"):
        """Generate the infrastructure diagram."""
        print(f"\nGenerating diagram: {output_file}.png")
        
        with Diagram(
            f"AWS Infrastructure - {self.profile_name}",
            filename=output_file,
            show=False,
            direction="TB",
            graph_attr={"nodesep": "1.0", "ranksep": "1.2", "pad": "0.6"}
        ):
            # Internet/Users
            users = User("Users")
            
            # Cloudflare DNS & CloudFront CDN with S3
            cloudflare_dns = None
            cloudfront_cdn = None
            s3_bucket = None
            
            with Cluster("Cloudflare"):
                cloudflare_dns = CloudFront("Cloudflare DNS")
            
            with Cluster("Content Delivery"):
                cloudfront_cdn = CloudFront("CloudFront CDN")
                # Create separate S3 nodes for prod and staging buckets if present
                buckets = self.resources.get('cf_s3_buckets', [])
                prod_bucket = next((b for b in buckets if 'nextjs-prod-live-media' in b or 'nextjs-prod' in b), None)
                stg_bucket = next((b for b in buckets if 'nextjs-stg-media' in b or 'nextjs-stg' in b), None)
                s3_prod = None
                s3_stg = None
                if prod_bucket:
                    s3_prod = S3(f"S3 ({prod_bucket})")
                if stg_bucket:
                    s3_stg = S3(f"S3 ({stg_bucket})")
                # Fallback: if neither specific bucket found but any buckets exist, create a generic S3 node listing up to 3
                s3_generic = None
                if not s3_prod and not s3_stg:
                    if buckets:
                        shown = ", ".join(buckets[:3])
                        label = f"S3 ({shown}{',...' if len(buckets) > 3 else ''})"
                    else:
                        label = "S3 (Static Assets)"
                    s3_generic = S3(label)
            
            # Group resources by VPC
            ec2_nodes = []
            ec2_nodes_by_subnet = {}  # subnet_id -> list of EC2 nodes
            ecs_nodes = []
            db_nodes = []
            subnet_clusters = {}
            subnet_nat_mapping = {}  # subnet_id -> nat_gateway_node
            vpc_resources = {}  # vpc_id -> {subnets, nat_gateways, ec2_instances, etc}
            
            if self.resources.get('ec2'):
                # Group instances by subnet
                for instance in self.resources['ec2']:
                    subnet_id = instance.get('SubnetId')
                    if not subnet_id:
                        continue
                    
                    if subnet_id not in subnet_clusters:
                        subnet_clusters[subnet_id] = []
                    subnet_clusters[subnet_id].append(instance)
            
            # Get subnet details and group by VPC
            subnets_dict = {}
            if self.resources.get('subnets'):
                for subnet in self.resources['subnets']:
                    subnets_dict[subnet['SubnetId']] = subnet
                    vpc_id = subnet.get('VpcId')
                    if vpc_id:
                        if vpc_id not in vpc_resources:
                            vpc_resources[vpc_id] = {
                                'vpc_info': subnet.get('VpcInfo', {}),
                                'subnets': [],
                                'nat_gateways': [],
                                'ec2_instances': [],
                                'rds_instances': [],
                                'alb_instances': []
                            }
                        vpc_resources[vpc_id]['subnets'].append(subnet)
            
            # Fetch all subnets for VPCs to ensure NAT Gateways can be mapped correctly
            try:
                ec2 = self.session.client('ec2')
                vpc_ids = list(vpc_resources.keys())
                if vpc_ids:
                    all_subnets_response = ec2.describe_subnets(
                        Filters=[{'Name': 'vpc-id', 'Values': vpc_ids}]
                    )
                    for subnet in all_subnets_response.get('Subnets', []):
                        subnet_id = subnet['SubnetId']
                        if subnet_id not in subnets_dict:
                            subnets_dict[subnet_id] = subnet
                            vpc_id = subnet.get('VpcId')
                            if vpc_id in vpc_resources and subnet_id not in [s['SubnetId'] for s in vpc_resources[vpc_id]['subnets']]:
                                vpc_resources[vpc_id]['subnets'].append(subnet)
            except Exception as e:
                print(f"  Warning: Could not fetch all subnets: {e}")
            
            # Group NAT Gateways by VPC
            if self.resources.get('nat_gateways'):
                for nat_gw in self.resources['nat_gateways']:
                    nat_subnet_id = nat_gw.get('SubnetId')
                    if nat_subnet_id and nat_subnet_id in subnets_dict:
                        nat_subnet = subnets_dict[nat_subnet_id]
                        vpc_id = nat_subnet.get('VpcId')
                        if vpc_id:
                            if vpc_id not in vpc_resources:
                                vpc_resources[vpc_id] = {
                                    'vpc_info': nat_subnet.get('VpcInfo', {}),
                                    'subnets': [nat_subnet],
                                    'nat_gateways': [nat_gw],
                                    'ec2_instances': [],
                                    'rds_instances': [],
                                    'alb_instances': []
                                }
                            else:
                                vpc_resources[vpc_id]['nat_gateways'].append(nat_gw)
            
            # Group EC2 instances by VPC
            for subnet_id, instances in subnet_clusters.items():
                if subnet_id in subnets_dict:
                    subnet = subnets_dict[subnet_id]
                    vpc_id = subnet.get('VpcId')
                    if vpc_id and vpc_id in vpc_resources:
                        vpc_resources[vpc_id]['ec2_instances'].extend(instances)
            
            # Group RDS by VPC
            if self.resources.get('rds'):
                for db_instance in self.resources['rds']:
                    vpc_id = db_instance.get('VpcId')
                    if vpc_id:
                        if vpc_id not in vpc_resources:
                            # Create VPC entry if it doesn't exist (for RDS-only VPCs)
                            vpc_resources[vpc_id] = {
                                'vpc_info': {},
                                'subnets': [],
                                'nat_gateways': [],
                                'ec2_instances': [],
                                'rds_instances': [],
                                'alb_instances': []
                            }
                        if 'rds_instances' not in vpc_resources[vpc_id]:
                            vpc_resources[vpc_id]['rds_instances'] = []
                        vpc_resources[vpc_id]['rds_instances'].append(db_instance)
            
            # Group ALBs by VPC
            if self.resources.get('alb'):
                for lb in self.resources['alb']:
                    vpc_id = lb.get('VpcId')
                    if vpc_id:
                        if vpc_id not in vpc_resources:
                            # Create VPC entry if it doesn't exist (for ALB-only VPCs)
                            vpc_resources[vpc_id] = {
                                'vpc_info': {},
                                'subnets': [],
                                'nat_gateways': [],
                                'ec2_instances': [],
                                'rds_instances': [],
                                'alb_instances': []
                            }
                        if 'alb_instances' not in vpc_resources[vpc_id]:
                            vpc_resources[vpc_id]['alb_instances'] = []
                        vpc_resources[vpc_id]['alb_instances'].append(lb)
            
            # Create NAT Gateway info mapping (for reference)
            nat_gateway_info = {}
            if self.resources.get('nat_gateways'):
                for nat_gw in self.resources['nat_gateways']:
                    nat_id = nat_gw.get('NatGatewayId', '')
                    nat_name = nat_id[:12]
                    if nat_gw.get('Tags'):
                        for tag in nat_gw['Tags']:
                            if tag.get('Key') == 'Name':
                                nat_name = tag.get('Value', nat_name)
                                break
                    nat_gateway_info[nat_id] = {'name': nat_name, 'nat_gw': nat_gw}
            
            # Map subnets to NAT Gateway IDs (for connections later)
            subnet_nat_id_mapping = {}  # subnet_id -> nat_gateway_id
            if self.resources.get('subnets'):
                for subnet in self.resources['subnets']:
                    nat_gw_id = subnet.get('NatGatewayId')
                    if nat_gw_id:
                        subnet_nat_id_mapping[subnet['SubnetId']] = nat_gw_id
            
            # Render VPCs
            nat_gateway_nodes = {}  # nat_id -> node (created within VPC context)
            vpc_rds_nodes = {}  # vpc_id -> list of RDS nodes
            vpc_ec2_nodes_map = {}  # vpc_id -> list of EC2 nodes in that VPC
            vpc_pimcore_nodes_map = {}  # vpc_id -> list of Pimcore nodes in that VPC
            vpc_medusa_nodes_map = {}  # vpc_id -> list of Medusa nodes in that VPC
            vpc_alb_nodes_map = {}  # vpc_id -> list of ALB nodes in that VPC
            all_alb_nodes = []  # All ALB nodes for connections
            ec2_nodes_pimcore = {}  # subnet_id -> list of Pimcore EC2 nodes
            ec2_nodes_medusa = {}  # subnet_id -> list of Medusa EC2 nodes
            ec2_nodes_non_pimcore = {}  # subnet_id -> list of non-Pimcore EC2 nodes
            
            for vpc_id, vpc_data in vpc_resources.items():
                vpc_info = vpc_data.get('vpc_info', {})
                vpc_name = self.get_vpc_name(vpc_info) if vpc_info else vpc_id[:12]
                
                with Cluster(f"VPC: {vpc_name}", graph_attr={"pad": "1.2", "nodesep": "1.4", "ranksep": "1.4"}):
                    # Create and display NAT Gateway nodes for this VPC
                    vpc_nat_nodes = {}
                    if vpc_data.get('nat_gateways'):
                        print(f"    Creating {len(vpc_data['nat_gateways'])} NAT Gateway(s) for VPC {vpc_name}")
                        with Cluster("NAT Gateways", graph_attr={"pad": "1.5", "nodesep": "3.0", "ranksep": "2.0"}):
                            for nat_gw in vpc_data['nat_gateways']:
                                nat_id = nat_gw.get('NatGatewayId')
                                if nat_id in nat_gateway_info:
                                    nat_name = nat_gateway_info[nat_id]['name']
                                    # Use first 4 words of name to avoid overlapping
                                    words = nat_name.split('-')
                                    nat_label = '-'.join(words[:4]) if len(words) > 4 else nat_name
                                    nat_node = NATGateway(nat_label)
                                    nat_gateway_nodes[nat_id] = nat_node
                                    vpc_nat_nodes[nat_id] = nat_node
                                    print(f"      Created NAT Gateway: {nat_name} ({nat_id[:12]})")
                                else:
                                    print(f"      Warning: NAT Gateway {nat_id} not found in nat_gateway_info")
                    else:
                        print(f"    No NAT Gateways found for VPC {vpc_name}")
                    
                    # Display ALBs for this VPC
                    vpc_alb_list = []
                    if vpc_data.get('alb_instances'):
                        with Cluster("Load Balancers"):
                            for lb in vpc_data['alb_instances']:
                                name = lb.get('LoadBalancerName', 'ALB')
                                alb_node = ALB(name)
                                all_alb_nodes.append(alb_node)
                                vpc_alb_list.append(alb_node)
                    vpc_alb_nodes_map[vpc_id] = vpc_alb_list
                    
                    # Group subnets by public/private
                    public_subnets = []
                    private_subnets = []
                    
                    for subnet in vpc_data['subnets']:
                        subnet_id = subnet['SubnetId']
                        is_public = subnet.get('IsPublic', False)
                        subnet_name = self.get_subnet_name(subnet)
                        nat_gw_id = subnet_nat_id_mapping.get(subnet_id)
                        nat_node = nat_gateway_nodes.get(nat_gw_id) if nat_gw_id else None
                        
                        subnet_data = {
                            'subnet_id': subnet_id,
                            'name': subnet_name,
                            'is_public': is_public,
                            'instances': [inst for inst in vpc_data['ec2_instances'] if inst.get('SubnetId') == subnet_id],
                            'nat_gateway_id': nat_gw_id,
                            'nat_gateway_node': nat_node
                        }
                        
                        if is_public:
                            public_subnets.append(subnet_data)
                        else:
                            private_subnets.append(subnet_data)
                    
                    # Render public subnets
                    for subnet_data in public_subnets:
                        cluster_label = f"{subnet_data['name']} (Public)"
                        subnet_ec2_nodes_non_pimcore = []
                        subnet_ec2_nodes_pimcore = []
                        subnet_ec2_nodes_medusa = []
                        with Cluster(cluster_label, graph_attr={"pad": "0.8", "nodesep": "1.0", "ranksep": "1.0"}):
                            for instance in subnet_data['instances']:
                                name = self.get_instance_name(instance)
                                ec2_node = EC2(name)
                                
                                # Check if instance is Pimcore
                                if instance in self.resources.get('pimcore_instances', []):
                                    subnet_ec2_nodes_pimcore.append(ec2_node)
                                    print(f"        [PIMCORE] {name} (will connect directly to RDS)")
                                # Check if instance is Medusa
                                elif instance in self.resources.get('medusa_instances', []):
                                    subnet_ec2_nodes_medusa.append(ec2_node)
                                    print(f"        [MEDUSA] {name} (will connect to RDS)")
                                else:
                                    subnet_ec2_nodes_non_pimcore.append(ec2_node)
                                    print(f"        [FRONTEND/APP] {name}")
                                
                                ec2_nodes.append(ec2_node)
                        
                        ec2_nodes_by_subnet[subnet_data['subnet_id']] = subnet_ec2_nodes_non_pimcore + subnet_ec2_nodes_pimcore + subnet_ec2_nodes_medusa
                        ec2_nodes_non_pimcore[subnet_data['subnet_id']] = subnet_ec2_nodes_non_pimcore
                        ec2_nodes_pimcore[subnet_data['subnet_id']] = subnet_ec2_nodes_pimcore
                        ec2_nodes_medusa[subnet_data['subnet_id']] = subnet_ec2_nodes_medusa
                    
                    # Render private subnets
                    for subnet_data in private_subnets:
                        cluster_label = f"{subnet_data['name']} (Private)"
                        subnet_ec2_nodes_non_pimcore = []
                        subnet_ec2_nodes_pimcore = []
                        subnet_ec2_nodes_medusa = []
                        with Cluster(cluster_label, graph_attr={"pad": "0.8", "nodesep": "1.0", "ranksep": "1.0"}):
                            for instance in subnet_data['instances']:
                                name = self.get_instance_name(instance)
                                ec2_node = EC2(name)
                                
                                # Check if instance is Pimcore
                                if instance in self.resources.get('pimcore_instances', []):
                                    subnet_ec2_nodes_pimcore.append(ec2_node)
                                    print(f"        [PIMCORE] {name} (will connect directly to RDS)")
                                # Check if instance is Medusa
                                elif instance in self.resources.get('medusa_instances', []):
                                    subnet_ec2_nodes_medusa.append(ec2_node)
                                    print(f"        [MEDUSA] {name} (will connect to RDS)")
                                else:
                                    subnet_ec2_nodes_non_pimcore.append(ec2_node)
                                    print(f"        [FRONTEND/APP] {name}")
                                
                                ec2_nodes.append(ec2_node)
                        
                        ec2_nodes_by_subnet[subnet_data['subnet_id']] = subnet_ec2_nodes_non_pimcore + subnet_ec2_nodes_pimcore + subnet_ec2_nodes_medusa
                        ec2_nodes_non_pimcore[subnet_data['subnet_id']] = subnet_ec2_nodes_non_pimcore
                        ec2_nodes_pimcore[subnet_data['subnet_id']] = subnet_ec2_nodes_pimcore
                        ec2_nodes_medusa[subnet_data['subnet_id']] = subnet_ec2_nodes_medusa
                    
                    # Store EC2 nodes for this VPC (separate Pimcore, Medusa, and non-Pimcore/Medusa)
                    vpc_ec2_list = []
                    vpc_pimcore_list = []
                    vpc_medusa_list = []
                    for subnet_data in public_subnets + private_subnets:
                        if subnet_data['subnet_id'] in ec2_nodes_by_subnet:
                            vpc_ec2_list.extend(ec2_nodes_non_pimcore.get(subnet_data['subnet_id'], []))
                            vpc_pimcore_list.extend(ec2_nodes_pimcore.get(subnet_data['subnet_id'], []))
                            vpc_medusa_list.extend(ec2_nodes_medusa.get(subnet_data['subnet_id'], []))
                    vpc_ec2_nodes_map[vpc_id] = vpc_ec2_list
                    vpc_pimcore_nodes_map[vpc_id] = vpc_pimcore_list
                    vpc_medusa_nodes_map[vpc_id] = vpc_medusa_list
                    
                    # Render RDS instances for this VPC
                    vpc_rds_list = []
                    if vpc_data.get('rds_instances'):
                        with Cluster("RDS"):
                            for db_instance in vpc_data['rds_instances']:
                                name = db_instance.get('DBInstanceIdentifier', 'RDS')
                                db_node = RDS(name)
                                db_nodes.append(db_node)
                                vpc_rds_list.append(db_node)
                    vpc_rds_nodes[vpc_id] = vpc_rds_list
            
            # ECS Clusters (outside VPC clusters for now)
            if self.resources.get('ecs'):
                with Cluster("ECS"):
                    for cluster in self.resources['ecs'][:5]:
                        name = cluster.get('clusterName', 'ECS')
                        ecs_node = ECS(name)
                        ecs_nodes.append(ecs_node)
            
            if self.resources.get('dynamodb'):
                with Cluster("DynamoDB"):
                    for table in self.resources['dynamodb'][:5]:
                        db_node = Dynamodb(table)
                        db_nodes.append(db_node)
            
            # Connect components
            # Users → Cloudflare DNS (for domain resolution to ALB)
            users >> Edge(label="Domain Lookup\n(usamedpremium.com, pimcore.usamedpremium.com,\nstaging.usamedpremium.com)") >> cloudflare_dns
            
            # Users → CloudFront CDN (for static assets)
            users >> Edge(label="Static Assets Request") >> cloudfront_cdn
            
            # CloudFront → S3 (origin for static assets)
            # Connect CloudFront to prod/staging S3 origins if present, otherwise to generic
            if 's3_prod' in locals() and s3_prod:
                cloudfront_cdn >> Edge(label="Origin Request") >> s3_prod
            if 's3_stg' in locals() and s3_stg:
                cloudfront_cdn >> Edge(label="Origin Request") >> s3_stg
            if 's3_generic' in locals() and s3_generic:
                cloudfront_cdn >> Edge(label="Origin Request") >> s3_generic
            
            # Cloudflare DNS resolves to ALBs based on VPC role (prod/dev)
            alb_nodes_list = [alb for alb_list in vpc_alb_nodes_map.values() for alb in alb_list]
            prod_albs = []
            dev_albs = []
            for vpc_id, alb_list in vpc_alb_nodes_map.items():
                vpc_info = vpc_resources.get(vpc_id, {}).get('vpc_info', {})
                vpc_name = self.get_vpc_name(vpc_info).lower() if vpc_info else ''
                if 'prod' in vpc_name or 'live' in vpc_name:
                    prod_albs.extend(alb_list)
                elif 'dev' in vpc_name or 'staging' in vpc_name:
                    dev_albs.extend(alb_list)

            # Prefer explicit prod/dev ALBs, otherwise fallback to first ALB found
            if prod_albs:
                cloudflare_dns >> Edge(label="usamedpremium.com\npimcore.usamedpremium.com") >> prod_albs[0]
            elif alb_nodes_list:
                cloudflare_dns >> Edge(label="usamedpremium.com\npimcore.usamedpremium.com") >> alb_nodes_list[0]

            if dev_albs:
                cloudflare_dns >> Edge(label="staging.usamedpremium.com") >> dev_albs[0]
            
            # Connect ALBs to compute resources in their VPC
            for vpc_id, alb_nodes in vpc_alb_nodes_map.items():
                if alb_nodes:
                    # ALB routes Frontend requests to Frontend target group (host/path based routing)
                    if vpc_id in vpc_ec2_nodes_map:
                        ec2_nodes_in_vpc = vpc_ec2_nodes_map[vpc_id]
                        for alb in alb_nodes:
                            for ec2 in ec2_nodes_in_vpc:
                                # ALB receives requests and routes to Frontend instances
                                alb >> Edge(color="blue") >> ec2
                                # Frontend instances call pimcore.usamedpremium.com which resolves via Cloudflare DNS to ALB
                                ec2 >> Edge(label="pimcore.usamedpremium.com (via NAT+DNS)", style="dotted") >> alb
                    
                    # ALB routes Pimcore requests to Pimcore target group (host/path based routing)
                    if vpc_id in vpc_pimcore_nodes_map:
                        pimcore_nodes_in_vpc = vpc_pimcore_nodes_map[vpc_id]
                        for alb in alb_nodes:
                            for pimcore in pimcore_nodes_in_vpc:
                                # ALB routes pimcore.usamedpremium.com requests to Pimcore target group
                                alb >> Edge(color="purple") >> pimcore
                    
                    # Connect ALBs to ECS (if any)
                    for alb in alb_nodes:
                        for ecs in ecs_nodes:
                            alb >> Edge(label="HTTP(S) Traffic") >> ecs
            
            # Connect NAT Gateways for external API calls
            for nat_gw_node in nat_gateway_nodes.values():
                users >> nat_gw_node
            
            # Connect private subnet instances to NAT Gateways (for external outbound traffic)
            for subnet_id, nat_gw_id in subnet_nat_id_mapping.items():
                if subnet_id in ec2_nodes_by_subnet and nat_gw_id in nat_gateway_nodes:
                    nat_gw_node = nat_gateway_nodes[nat_gw_id]
                    # Frontend/App instances use NAT for external API calls
                    for ec2_node in ec2_nodes_non_pimcore.get(subnet_id, []):
                        ec2_node >> Edge(label="External APIs", color="green") >> nat_gw_node
                    # Pimcore might also use NAT for external API calls
                    for ec2_node in ec2_nodes_pimcore.get(subnet_id, []):
                        ec2_node >> Edge(label="External APIs") >> nat_gw_node
            
            # Connect Pimcore instances directly to RDS (internal database access)
            for vpc_id, rds_nodes in vpc_rds_nodes.items():
                if vpc_id in vpc_pimcore_nodes_map:
                    pimcore_nodes_in_vpc = vpc_pimcore_nodes_map[vpc_id]
                    for pimcore in pimcore_nodes_in_vpc:
                        for rds in rds_nodes:
                            pimcore >> Edge(color="red") >> rds
            
            # Connect Medusa instances directly to RDS (internal database access)
            for vpc_id, rds_nodes in vpc_rds_nodes.items():
                if vpc_id in vpc_medusa_nodes_map:
                    medusa_nodes_in_vpc = vpc_medusa_nodes_map[vpc_id]
                    for medusa in medusa_nodes_in_vpc:
                        for rds in rds_nodes:
                            medusa >> Edge(color="orange") >> rds
            
            # Connect ECS to databases (if ECS is in VPC, but for now connect all)
            for ecs in ecs_nodes:
                for db in db_nodes:
                    ecs >> db
        
        print(f"Diagram saved as {output_file}.png")


def main():
    """Main function."""
    profile_name = "devops-hamza"
    
    if len(sys.argv) > 1:
        profile_name = sys.argv[1]
    
    print(f"Using AWS profile: {profile_name}")
    
    try:
        diagram_gen = AWSInfraDiagram(profile_name=profile_name)
        diagram_gen.discover_resources()
        diagram_gen.generate_diagram()
        print("\n✓ Diagram generation complete!")
    except Exception as e:
        print(f"\n✗ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()

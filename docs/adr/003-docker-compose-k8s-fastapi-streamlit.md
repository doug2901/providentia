# ADR-003: Stack de Execução (Docker Compose + K8s-ready) e Separação FastAPI/Streamlit

- **Status:** Aceito
- **Data:** 2026-12-16

## Contexto
O Providentia tem um único usuário (execução local), mas também serve como case de portfólio para Engenharia de Plataforma. É necessário equilibrar velocidade de entrega e baixo custo operacional com boas práticas de produção (desacoplamento e portabilidade cloud-native).

## Decisão
1. **Runtime:** Operar no dia a dia com **Docker Compose** (zero custo de cluster gerenciado), mantendo todos os serviços *stateless* (12-Factor) e fornecendo manifestos prontos em `deploy/k8s/` (Deployments, Services, ConfigMap, Secret, Probes e CronJob para o ETL) validados localmente via KinD.
2. **Backend/Frontend:** Expor o motor via **FastAPI** (REST + OpenAPI) e construir a interface v1 em **Streamlit** consumindo a API via HTTP (nunca acessando o PostgreSQL diretamente).

## Alternativas Consideradas
- **Cluster Kubernetes em nuvem (EKS/AKS/GKE):** Custo financeiro desnecessário para 1 usuário sem ganho funcional real.
- **Streamlit monolítico acessando o banco direto:** Mais rápido no dia 1, mas acopla UI ao domínio e ao banco, inviabilizando reuso ou troca futura do frontend.
- **React / Next.js:** Aumentaria o escopo de build, estado e manutenção em um domínio onde o foco do projeto é engenharia de backend, dados e plataforma.

## Consequências
- **Positivas:** Sobe localmente em segundos com `docker compose up`; API documentada e testável independentemente da UI; pronta para migrar para Kubernetes sem refatorar código; frontend v1 funcional com baixo esforço de manutenção.
- **Negativas:** Interface Streamlit tem aparência menos customizável que uma SPA React (aceitável para o escopo v1, com possibilidade de troca futura sem alterar backend ou banco).
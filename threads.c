#include <stdio.h>
#include <stdlib.h>
#include <pthread.h>

typedef struct
{
	int a;
	int b;
}threadArg;

void* threadSum(void* arg)
{
	int a=((threadArg *)arg)->a;
	int b=((threadArg *)arg)->b;
	int *sum=malloc(sizeof(int));
	*sum=a+b;
	return sum;
}

int main(int argc, char* argv[])
{
	if(argc!=3)
	{
		printf("Usage: %s <num1> <num2>\n", argv[0]);
		return 1;
	}
	int a=atoi(argv[1]);
	int b=atoi(argv[2]);

	threadArg* ta=malloc(sizeof(threadArg));
	ta->a=a;
	ta->b=b;

	pthread_t tid;
	pthread_create(&tid, NULL, &threadSum, ta);

	int *sum;
	pthread_join(tid,(void **) &sum);

	printf("Sum is: %d\n", *sum);

	free(ta);
	free(sum);

	return 0;
}	
